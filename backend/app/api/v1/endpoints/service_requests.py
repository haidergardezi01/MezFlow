"""Service requests (Module 11): diners ask for a waiter, water or other help; staff work the queue."""
from datetime import datetime
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_db, require_roles
from app.models.base import get_utc_now
from app.models.service_request import ServiceRequest, ServiceRequestKind, ServiceRequestStatus
from app.models.session import Diner, SessionStatus, TableSession
from app.models.user import User, UserRole
from app.services import rate_limit
from app.services.audit import record_audit_log
from app.services.realtime import kds_connection_manager, session_connection_manager

router = APIRouter()

FLOOR_ROLES = [UserRole.MANAGER, UserRole.SERVICE_STAFF, UserRole.CASHIER]
LABELS = {"waiter": "Call waiter", "water": "Water refill", "other": "Help needed"}


class ServiceRequestCreate(BaseModel):
    kind: ServiceRequestKind
    note: Optional[str] = Field(None, max_length=200)


class ServiceRequestOut(BaseModel):
    id: UUID
    session_id: UUID
    table_id: UUID
    table_number: int
    table_name: Optional[str] = None
    kind: str
    label: str
    note: Optional[str] = None
    status: str
    diner_name: Optional[str] = None
    created_at: datetime
    acknowledged_at: Optional[datetime] = None
    acknowledged_by: Optional[str] = None
    done_at: Optional[datetime] = None


def _out(r: ServiceRequest) -> ServiceRequestOut:
    by = None
    if r.acknowledged_by is not None:
        by = r.acknowledged_by.profile.display_name if r.acknowledged_by.profile else r.acknowledged_by.email
    return ServiceRequestOut(
        id=r.id, session_id=r.session_id, table_id=r.table_id, table_number=r.table.table_number,
        table_name=r.table.name, kind=r.kind, label=LABELS.get(r.kind, r.kind), note=r.note, status=r.status,
        diner_name=r.diner.display_name if r.diner else None, created_at=r.created_at,
        acknowledged_at=r.acknowledged_at, acknowledged_by=by, done_at=r.done_at,
    )


def _loaded():
    from app.models.user import User as U
    return select(ServiceRequest).options(
        selectinload(ServiceRequest.table),
        selectinload(ServiceRequest.diner),
        selectinload(ServiceRequest.acknowledged_by).selectinload(U.profile),
    )


def _diner(x_diner_id: Optional[str] = Header(None)) -> UUID:
    try:
        return UUID(x_diner_id or "")
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Header 'X-Diner-ID' is required.")


async def _broadcast(r: ServiceRequest, event: str) -> None:
    payload = {"event": event, "request_id": str(r.id), "table_id": str(r.table_id), "table_number": r.table.table_number,
               "kind": r.kind, "label": LABELS.get(r.kind, r.kind), "status": r.status,
               "updated_at": get_utc_now().isoformat()}
    await kds_connection_manager.publish_event(r.restaurant_id, payload)
    await session_connection_manager.publish_event(r.session_id, payload)


# --- Diner side --------------------------------------------------------------------

@router.post("/sessions/{session_id}/service-requests", response_model=ServiceRequestOut, status_code=status.HTTP_201_CREATED)
async def create_request(
    session_id: UUID,
    data: ServiceRequestCreate,
    request: Request,
    diner_id: UUID = Depends(_diner),
    db: AsyncSession = Depends(get_db),
):
    diner = (await db.execute(select(Diner).where(Diner.id == diner_id))).scalar_one_or_none()
    if not diner or diner.session_id != session_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only diners at this table can call staff.")
    sess = (await db.execute(select(TableSession).where(TableSession.id == session_id))).scalar_one()
    if sess.status in (SessionStatus.CLOSED, SessionStatus.COMPLETED):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This table's visit has ended.")
    rate_limit.check(f"service:{session_id}", limit=6)

    # The same kind of request already waiting for this table: return it instead of a duplicate
    existing = (
        await db.execute(
            _loaded().where(
                ServiceRequest.session_id == session_id,
                ServiceRequest.kind == data.kind.value,
                ServiceRequest.status != ServiceRequestStatus.DONE.value,
            )
        )
    ).scalars().first()
    if existing:
        return _out(existing)

    r = ServiceRequest(restaurant_id=sess.restaurant_id, session_id=session_id, table_id=sess.table_id,
                       diner_id=diner.id, kind=data.kind.value, note=(data.note or "").strip() or None,
                       status=ServiceRequestStatus.OPEN.value)
    db.add(r)
    await db.flush()
    await record_audit_log(db, sess.restaurant_id, "SERVICE_REQUESTED", resource_type="service_request",
                           resource_id=str(r.id), details={"kind": r.kind, "by": diner.display_name})
    await db.commit()
    r = (await db.execute(_loaded().where(ServiceRequest.id == r.id))).scalar_one()
    await _broadcast(r, "SERVICE_REQUESTED")
    return _out(r)


@router.get("/sessions/{session_id}/service-requests", response_model=List[ServiceRequestOut])
async def my_requests(session_id: UUID, diner_id: UUID = Depends(_diner), db: AsyncSession = Depends(get_db)):
    diner = (await db.execute(select(Diner).where(Diner.id == diner_id))).scalar_one_or_none()
    if not diner or diner.session_id != session_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only diners at this table can see its requests.")
    rows = (await db.execute(_loaded().where(ServiceRequest.session_id == session_id).order_by(ServiceRequest.created_at.desc()))).scalars().all()
    return [_out(r) for r in rows]


# --- Staff side --------------------------------------------------------------------

@router.get("/service-requests", response_model=List[ServiceRequestOut])
async def queue(
    include_done: bool = False,
    current_user: User = Depends(require_roles(FLOOR_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    """Open requests, longest waiting first (ties by table number)."""
    q = _loaded().where(ServiceRequest.restaurant_id == current_user.restaurant_id)
    if not include_done:
        q = q.where(ServiceRequest.status != ServiceRequestStatus.DONE.value)
    rows = (await db.execute(q.order_by(ServiceRequest.created_at.asc()))).scalars().all()
    rows.sort(key=lambda r: (r.created_at, r.table.table_number))
    return [_out(r) for r in rows]


async def _move(db: AsyncSession, request_id: UUID, user: User, to: ServiceRequestStatus) -> ServiceRequestOut:
    r = (
        await db.execute(_loaded().where(ServiceRequest.id == request_id, ServiceRequest.restaurant_id == user.restaurant_id))
    ).scalar_one_or_none()
    if not r:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Request not found.")
    if r.status == ServiceRequestStatus.DONE.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This request is already done.")
    now = get_utc_now()
    if to == ServiceRequestStatus.ACKNOWLEDGED:
        if r.status != ServiceRequestStatus.OPEN.value:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Someone is already on it.")
        r.acknowledged_at = now
        r.acknowledged_by_user_id = user.id
    else:
        if not r.acknowledged_at:
            r.acknowledged_at = now
            r.acknowledged_by_user_id = user.id
        r.done_at = now
    r.status = to.value
    await record_audit_log(db, r.restaurant_id, f"SERVICE_REQUEST_{to.value.upper()}", user_id=user.id,
                           resource_type="service_request", resource_id=str(r.id),
                           details={"kind": r.kind, "table_number": r.table.table_number})
    await db.commit()
    r = (await db.execute(_loaded().where(ServiceRequest.id == r.id).execution_options(populate_existing=True))).scalar_one()
    await _broadcast(r, "SERVICE_REQUEST_UPDATED")
    return _out(r)


@router.post("/service-requests/{request_id}/acknowledge", response_model=ServiceRequestOut)
async def acknowledge(request_id: UUID, current_user: User = Depends(require_roles(FLOOR_ROLES)), db: AsyncSession = Depends(get_db)):
    return await _move(db, request_id, current_user, ServiceRequestStatus.ACKNOWLEDGED)


@router.post("/service-requests/{request_id}/done", response_model=ServiceRequestOut)
async def done(request_id: UUID, current_user: User = Depends(require_roles(FLOOR_ROLES)), db: AsyncSession = Depends(get_db)):
    return await _move(db, request_id, current_user, ServiceRequestStatus.DONE)
