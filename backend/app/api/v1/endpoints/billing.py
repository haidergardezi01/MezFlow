"""Bills, payments, table cleanup and the live floor board (Modules 8 and 9)."""
from decimal import Decimal
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, require_roles
from app.models.session import Diner
from app.models.user import User, UserRole
from app.services import billing_service
from app.services.billing_service import BillResponse, FloorTable

router = APIRouter()

FLOOR_ROLES = [UserRole.MANAGER, UserRole.SERVICE_STAFF, UserRole.CASHIER]
CASH_ROLES = [UserRole.MANAGER, UserRole.CASHIER]


class PaymentRequest(BaseModel):
    method: str = Field(..., description="cash or card")
    amount_received: Optional[Decimal] = Field(None, ge=0, description="Cash handed over (for change)")
    expected_total: Optional[Decimal] = Field(None, ge=0, description="Total the cashier saw; refused if the bill changed")


class CloseRequest(BaseModel):
    reason: str = Field("Left without ordering", min_length=3, max_length=200)


def _diner_header(x_diner_id: Optional[str] = Header(None)) -> UUID:
    try:
        return UUID(x_diner_id or "")
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Header 'X-Diner-ID' is required.")


# --- Diner side --------------------------------------------------------------------

@router.get("/sessions/{session_id}/bill", response_model=BillResponse, tags=["Billing & Payments"])
async def view_my_bill(session_id: UUID, diner_id: UUID = Depends(_diner_header), db: AsyncSession = Depends(get_db)):
    """A diner sees the table's bill as the server calculates it."""
    diner = (await db.execute(select(Diner).where(Diner.id == diner_id))).scalar_one_or_none()
    if not diner or diner.session_id != session_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only diners at this table can see its bill.")
    return await billing_service.compute_bill(db, session_id)


@router.post("/sessions/{session_id}/bill-request", response_model=BillResponse, tags=["Billing & Payments"])
async def ask_for_bill(session_id: UUID, diner_id: UUID = Depends(_diner_header), db: AsyncSession = Depends(get_db)):
    """Customer asks for the bill; waiters and the cashier are alerted."""
    return await billing_service.request_bill(db, session_id, diner_id)


# --- Staff side --------------------------------------------------------------------

@router.get("/billing/floor", response_model=List[FloorTable], tags=["Billing & Payments"])
async def live_floor(current_user: User = Depends(require_roles(FLOOR_ROLES)), db: AsyncSession = Depends(get_db)):
    """Every table with its state, diners, open orders, running total and bill request."""
    return await billing_service.floor_view(db, current_user.restaurant_id)


@router.get("/billing/sessions/{session_id}", response_model=BillResponse, tags=["Billing & Payments"])
async def staff_view_bill(session_id: UUID, current_user: User = Depends(require_roles(FLOOR_ROLES)), db: AsyncSession = Depends(get_db)):
    bill = await billing_service.compute_bill(db, session_id)
    sess = await billing_service._load_session(db, session_id)
    if sess.restaurant_id != current_user.restaurant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dining session not found.")
    return bill


@router.post("/billing/sessions/{session_id}/pay", response_model=BillResponse, tags=["Billing & Payments"])
async def take_payment(
    session_id: UUID,
    data: PaymentRequest,
    current_user: User = Depends(require_roles(CASH_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    """Cashier records cash or card; the session closes and the table waits for cleanup."""
    return await billing_service.record_payment(
        db, session_id, data.method, current_user, data.amount_received, data.expected_total
    )


@router.post("/billing/sessions/{session_id}/close", response_model=BillResponse, tags=["Billing & Payments"])
async def close_unbilled(
    session_id: UUID,
    data: CloseRequest = CloseRequest(),
    current_user: User = Depends(require_roles(FLOOR_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    """Close a table that has nothing to pay (left without ordering / everything cancelled)."""
    return await billing_service.close_without_payment(db, session_id, current_user, data.reason)


@router.post("/tables/{table_id}/cleaned", response_model=FloorTable, tags=["Billing & Payments"])
async def table_cleaned(table_id: UUID, current_user: User = Depends(require_roles(FLOOR_ROLES)), db: AsyncSession = Depends(get_db)):
    """Staff confirm the table is clean: awaiting cleanup -> available."""
    return await billing_service.mark_table_cleaned(db, table_id, current_user)
