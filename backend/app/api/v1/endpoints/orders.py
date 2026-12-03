from typing import Optional
from uuid import UUID
from fastapi import APIRouter, Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, require_staff, security_bearer
from app.models.order import Order
from app.models.session import Diner
from app.models.user import User
from app.schemas.order import OrderResponse, OrderStatusUpdateRequest
from app.services.order_service import get_order_detail, update_order_status

router = APIRouter()


@router.get(
    "/{order_id}",
    response_model=OrderResponse,
    tags=["Order Tracking"],
    summary="Get single order details and progress timeline",
)
async def get_order(
    order_id: UUID,
    x_diner_id: Optional[str] = Header(None),
    auth: Optional[HTTPAuthorizationCredentials] = Depends(security_bearer),
    db: AsyncSession = Depends(get_db),
):
    """Order details for a diner of that table, or for staff of that restaurant."""
    order = (await db.execute(select(Order).where(Order.id == order_id))).scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    allowed = False
    if x_diner_id:
        try:
            diner = (await db.execute(select(Diner).where(Diner.id == UUID(x_diner_id)))).scalar_one_or_none()
            allowed = bool(diner and diner.session_id == order.session_id)
        except ValueError:
            allowed = False
    if not allowed and auth and auth.credentials:
        try:
            user = await get_current_user(auth, db)
            allowed = user.restaurant_id == order.restaurant_id and user.role.value != "customer"
        except HTTPException:
            allowed = False
    if not allowed:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    return await get_order_detail(db, order_id)


@router.patch(
    "/{order_id}/status",
    response_model=OrderResponse,
    tags=["Order Administration"],
    summary="Update order status (Kitchen & Staff)",
)
async def change_order_status(
    order_id: UUID,
    data: OrderStatusUpdateRequest,
    current_user: User = Depends(require_staff()),
    db: AsyncSession = Depends(get_db),
):
    """
    Advances or changes order status (NEW, CONFIRMED, PREPARING, READY, DISPATCHED, CANCELLED).
    Broadcasts ORDER_STATUS_CHANGED event to table session and KDS channel.
    (FR-M3-07, NFR-02)
    """
    if data.status.strip().upper() == "CANCELLED":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cancel an order from the kitchen screen so the table is told the reason.",
        )
    return await update_order_status(
        db=db,
        order_id=order_id,
        new_status_str=data.status,
        user=current_user,
    )
