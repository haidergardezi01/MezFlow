"""Bills, payments and the table lifecycle (Modules 8 and 9).

Session (digital) and table (physical) are separate:
  table:   available -> occupied -> awaiting_cleanup -> available
  session: ACTIVE -> (bill requested) -> CLOSED when the cashier records payment
Payment closes the session but leaves the table in awaiting_cleanup until staff
confirm it has been cleaned.
"""
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import List, Optional
from uuid import UUID

from fastapi import HTTPException, status
from pydantic import BaseModel
from sqlalchemy import delete as sa_delete, func, select, update as sa_update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.base import get_utc_now
from app.models.order import Order, OrderItem, OrderStatus
from app.models.payment import Payment, PaymentMethod
from app.models.restaurant import Restaurant
from app.models.session import Diner, SessionStatus, TableSession
from app.models.table import Table, TableStatus
from app.models.user import User
from app.services.audit import record_audit_log
from app.services.realtime import kds_connection_manager, session_connection_manager

CENT = Decimal("0.01")
KITCHEN_OPEN = (OrderStatus.NEW, OrderStatus.CONFIRMED, OrderStatus.PREPARING)


def _money(value: Decimal) -> Decimal:
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


class BillLine(BaseModel):
    order_number: str
    item_name: str
    quantity: int
    unit_price: Decimal
    total_price: Decimal
    options: List[str] = []


class BillResponse(BaseModel):
    session_id: UUID
    table_id: UUID
    table_number: int
    table_name: Optional[str] = None
    restaurant_name: str
    currency: str
    status: str
    lines: List[BillLine]
    subtotal: Decimal
    service_charge_rate: Decimal
    service_charge: Decimal
    tax_rate: Decimal
    tax_amount: Decimal
    total: Decimal
    orders_in_kitchen: int
    bill_requested_at: Optional[datetime] = None
    opened_at: datetime
    paid: bool = False
    payment_method: Optional[str] = None
    paid_at: Optional[datetime] = None


class FloorTable(BaseModel):
    table_id: UUID
    table_number: int
    table_name: Optional[str] = None
    capacity: int
    status: str
    session_id: Optional[UUID] = None
    diners: int = 0
    orders: int = 0
    orders_in_kitchen: int = 0
    orders_ready: int = 0
    running_total: Decimal = Decimal("0.00")
    bill_requested_at: Optional[datetime] = None
    occupied_since: Optional[datetime] = None
    waiting_since: Optional[datetime] = None  # when the table started waiting (bill or cleanup)


async def _staff_event(restaurant_id, event: dict) -> None:
    """Restaurant-wide staff feed (kitchen, waiters, cashier, console all listen)."""
    await kds_connection_manager.publish_event(restaurant_id, {**event, "updated_at": get_utc_now().isoformat()})


async def _load_session(db: AsyncSession, session_id: UUID) -> TableSession:
    sess = (
        await db.execute(
            select(TableSession)
            .where(TableSession.id == session_id)
            .options(selectinload(TableSession.table), selectinload(TableSession.restaurant))
        )
    ).scalar_one_or_none()
    if not sess:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dining session not found.")
    return sess


async def compute_bill(db: AsyncSession, session_id: UUID) -> BillResponse:
    """Builds the bill from the server's own order records and the restaurant's rates.

    Every line uses the price the server fixed when the order was placed (taken from the
    stored menu at that moment); nothing the customer's device sends is used.
    """
    sess = await _load_session(db, session_id)
    restaurant: Restaurant = sess.restaurant
    orders = (
        await db.execute(
            select(Order)
            .where(Order.session_id == session_id, Order.status != OrderStatus.CANCELLED)
            .options(selectinload(Order.items).selectinload(OrderItem.modifiers))
            .order_by(Order.placed_at)
        )
    ).scalars().all()

    lines: List[BillLine] = []
    subtotal = Decimal("0.00")
    for order in orders:
        for item in order.items:
            line_total = _money(Decimal(str(item.unit_price)) * item.quantity)
            subtotal += line_total
            lines.append(
                BillLine(
                    order_number=order.display_number,
                    item_name=item.item_name,
                    quantity=item.quantity,
                    unit_price=_money(Decimal(str(item.unit_price))),
                    total_price=line_total,
                    options=[m.option_name for m in item.modifiers],
                )
            )

    service_rate = Decimal(str(restaurant.service_charge_rate or 0))
    tax_rate = Decimal(str(restaurant.tax_rate or 0))
    service_charge = _money(subtotal * service_rate / 100)
    tax_amount = _money(subtotal * tax_rate / 100)
    payment = (await db.execute(select(Payment).where(Payment.session_id == session_id))).scalar_one_or_none()

    return BillResponse(
        session_id=sess.id,
        table_id=sess.table_id,
        table_number=sess.table.table_number,
        table_name=sess.table.name,
        restaurant_name=restaurant.name,
        currency=restaurant.currency,
        status=sess.status.value,
        lines=lines,
        subtotal=_money(subtotal),
        service_charge_rate=service_rate,
        service_charge=service_charge,
        tax_rate=tax_rate,
        tax_amount=tax_amount,
        total=_money(subtotal + service_charge + tax_amount),
        orders_in_kitchen=sum(1 for o in orders if o.status in KITCHEN_OPEN),
        bill_requested_at=sess.bill_requested_at,
        opened_at=sess.opened_at,
        paid=payment is not None,
        payment_method=payment.method if payment else None,
        paid_at=payment.paid_at if payment else None,
    )


async def request_bill(db: AsyncSession, session_id: UUID, diner_id: UUID) -> BillResponse:
    diner = (await db.execute(select(Diner).where(Diner.id == diner_id))).scalar_one_or_none()
    if not diner or diner.session_id != session_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only diners at this table can ask for its bill.")
    sess = await _load_session(db, session_id)
    if sess.status in (SessionStatus.CLOSED, SessionStatus.COMPLETED):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This table's bill is already settled.")
    has_orders = (
        await db.execute(select(func.count(Order.id)).where(Order.session_id == session_id, Order.status != OrderStatus.CANCELLED))
    ).scalar_one()
    if not has_orders:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nothing to bill yet. Place an order first.")

    first_request = sess.bill_requested_at is None
    if first_request:
        sess.bill_requested_at = get_utc_now()
        await record_audit_log(
            db, sess.restaurant_id, "BILL_REQUESTED", resource_type="table_session", resource_id=str(sess.id),
            details={"table_number": sess.table.table_number, "requested_by": diner.display_name},
        )
        await db.commit()

    bill = await compute_bill(db, session_id)
    if first_request:
        event = {"event": "BILL_REQUESTED", "session_id": str(sess.id), "table_id": str(sess.table_id),
                 "table_number": sess.table.table_number, "total": float(bill.total), "requested_by": diner.display_name}
        await _staff_event(sess.restaurant_id, event)
        await session_connection_manager.publish_event(sess.id, event)
    return bill


async def record_payment(
    db: AsyncSession,
    session_id: UUID,
    method: str,
    user: User,
    amount_received: Optional[Decimal] = None,
    expected_total: Optional[Decimal] = None,
) -> BillResponse:
    # Lock the session row: an order being placed holds this lock, so the bill below
    # always includes it (and two cashiers cannot pay the same table at once).
    locked = (await db.execute(
        select(TableSession.id).where(TableSession.id == session_id).with_for_update()
    )).scalar_one_or_none()
    if not locked:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dining session not found.")
    sess = await _load_session(db, session_id)
    await db.refresh(sess)
    if sess.restaurant_id != user.restaurant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dining session not found.")
    if sess.status in (SessionStatus.CLOSED, SessionStatus.COMPLETED):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This bill has already been paid.")
    if sess.status == SessionStatus.SUBMITTING:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An order is being placed right now. Try again in a moment.")
    try:
        pay_method = PaymentMethod(method.lower())
    except ValueError:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Payment method must be cash or card.")

    bill = await compute_bill(db, session_id)  # recomputed on the server at the moment of payment
    if not bill.lines:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This table has no orders to pay for.")
    if bill.orders_in_kitchen:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"{bill.orders_in_kitchen} order(s) are still in the kitchen. Close the bill once all food is served.",
        )
    if expected_total is not None and _money(expected_total) != bill.total:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"The bill changed to {bill.currency} {bill.total} (it was {_money(expected_total)}). Please check it again before taking payment.",
        )

    change_due = None
    if pay_method == PaymentMethod.CASH:
        if amount_received is None:
            amount_received = bill.total
        amount_received = _money(amount_received)
        if amount_received < bill.total:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cash received ({amount_received}) is less than the bill ({bill.total}).",
            )
        change_due = _money(amount_received - bill.total)
    else:
        amount_received = bill.total

    now = get_utc_now()
    db.add(
        Payment(
            restaurant_id=sess.restaurant_id, session_id=sess.id, table_id=sess.table_id, method=pay_method.value,
            subtotal=bill.subtotal, service_charge=bill.service_charge, tax_amount=bill.tax_amount,
            total_amount=bill.total, amount_received=amount_received, change_due=change_due,
            received_by_user_id=user.id, paid_at=now,
        )
    )
    sess.status = SessionStatus.CLOSED
    sess.closed_at = now
    sess.total_amount = bill.total
    table = sess.table
    table.status = TableStatus.AWAITING_CLEANUP  # payment does not free the table
    await _finish_requests(db, sess.id, now)
    await record_audit_log(
        db, sess.restaurant_id, "BILL_PAID", user_id=user.id, resource_type="table_session", resource_id=str(sess.id),
        details={"table_number": table.table_number, "method": pay_method.value, "total": str(bill.total),
                 "subtotal": str(bill.subtotal), "service_charge": str(bill.service_charge), "tax": str(bill.tax_amount)},
    )
    await record_audit_log(
        db, sess.restaurant_id, "TABLE_STATUS_CHANGED", user_id=user.id, resource_type="table", resource_id=str(table.id),
        details={"table_number": table.table_number, "from": "occupied", "to": "awaiting_cleanup"},
    )
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This bill has already been paid.")

    await session_connection_manager.publish_event(
        sess.id, {"event": "SESSION_CLOSED", "session_id": str(sess.id), "total": float(bill.total), "method": pay_method.value}
    )
    await _staff_event(sess.restaurant_id, {"event": "BILL_PAID", "session_id": str(sess.id), "table_id": str(table.id),
                                            "table_number": table.table_number, "total": float(bill.total)})
    await _staff_event(sess.restaurant_id, {"event": "TABLE_STATUS_CHANGED", "table_id": str(table.id),
                                            "table_number": table.table_number, "status": "awaiting_cleanup"})
    return await compute_bill(db, session_id)


async def _finish_requests(db: AsyncSession, session_id, now) -> None:
    from app.models.service_request import ServiceRequest, ServiceRequestStatus
    await db.execute(
        sa_update(ServiceRequest)
        .where(ServiceRequest.session_id == session_id, ServiceRequest.status != ServiceRequestStatus.DONE.value)
        .values(status=ServiceRequestStatus.DONE.value, done_at=now)
    )


async def close_without_payment(db: AsyncSession, session_id: UUID, user: User, reason: str) -> BillResponse:
    """For a table that leaves with nothing to pay (never ordered, or every order cancelled)."""
    locked = (await db.execute(
        select(TableSession.id).where(TableSession.id == session_id).with_for_update()
    )).scalar_one_or_none()
    if not locked:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dining session not found.")
    sess = await _load_session(db, session_id)
    await db.refresh(sess)
    if sess.restaurant_id != user.restaurant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dining session not found.")
    if sess.status in (SessionStatus.CLOSED, SessionStatus.COMPLETED):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This table's visit is already closed.")
    bill = await compute_bill(db, session_id)
    if bill.lines:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="This table has orders to pay for. Take the payment instead.")
    now = get_utc_now()
    sess.status = SessionStatus.CLOSED
    sess.closed_at = now
    sess.total_amount = Decimal("0.00")
    table = sess.table
    table.status = TableStatus.AWAITING_CLEANUP
    await _finish_requests(db, sess.id, now)
    from app.models.session import CartItem
    await db.execute(sa_delete(CartItem).where(CartItem.session_id == sess.id))
    await record_audit_log(
        db, sess.restaurant_id, "SESSION_CLOSED_NO_BILL", user_id=user.id, resource_type="table_session",
        resource_id=str(sess.id), details={"table_number": table.table_number, "reason": reason},
    )
    await record_audit_log(
        db, sess.restaurant_id, "TABLE_STATUS_CHANGED", user_id=user.id, resource_type="table", resource_id=str(table.id),
        details={"table_number": table.table_number, "from": "occupied", "to": "awaiting_cleanup"},
    )
    await db.commit()
    await session_connection_manager.publish_event(sess.id, {"event": "SESSION_CLOSED", "session_id": str(sess.id), "total": 0})
    await _staff_event(sess.restaurant_id, {"event": "TABLE_STATUS_CHANGED", "table_id": str(table.id),
                                            "table_number": table.table_number, "status": "awaiting_cleanup"})
    return await compute_bill(db, session_id)


async def mark_table_cleaned(db: AsyncSession, table_id: UUID, user: User) -> FloorTable:
    table = (
        await db.execute(select(Table).where(Table.id == table_id, Table.restaurant_id == user.restaurant_id))
    ).scalar_one_or_none()
    if not table:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Table not found.")
    if table.status != TableStatus.AWAITING_CLEANUP:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Only a table waiting for cleanup can be marked clean (this one is {table.status.value.replace('_', ' ')}).",
        )
    table.status = TableStatus.AVAILABLE
    await record_audit_log(
        db, table.restaurant_id, "TABLE_STATUS_CHANGED", user_id=user.id, resource_type="table", resource_id=str(table.id),
        details={"table_number": table.table_number, "from": "awaiting_cleanup", "to": "available"},
    )
    await db.commit()
    await _staff_event(table.restaurant_id, {"event": "TABLE_STATUS_CHANGED", "table_id": str(table.id),
                                             "table_number": table.table_number, "status": "available"})
    return FloorTable(table_id=table.id, table_number=table.table_number, table_name=table.name,
                      capacity=table.capacity, status=table.status.value)


async def floor_view(db: AsyncSession, restaurant_id: UUID) -> List[FloorTable]:
    """Live table board for waiters, cashier and manager."""
    tables = (
        await db.execute(select(Table).where(Table.restaurant_id == restaurant_id).order_by(Table.table_number))
    ).scalars().all()
    sessions = (
        await db.execute(
            select(TableSession)
            .where(TableSession.restaurant_id == restaurant_id,
                   TableSession.status.in_([SessionStatus.ACTIVE, SessionStatus.SUBMITTING]))
            .options(selectinload(TableSession.diners), selectinload(TableSession.orders))
        )
    ).scalars().all()
    by_table = {s.table_id: s for s in sessions}

    # When a table entered cleanup = time of its last payment
    last_paid = dict(
        (
            await db.execute(
                select(Payment.table_id, func.max(Payment.paid_at))
                .where(Payment.restaurant_id == restaurant_id)
                .group_by(Payment.table_id)
            )
        ).all()
    )

    board: List[FloorTable] = []
    for t in tables:
        s = by_table.get(t.id)
        row = FloorTable(table_id=t.id, table_number=t.table_number, table_name=t.name, capacity=t.capacity,
                         status=t.status.value)
        if s:
            live = [o for o in s.orders if o.status != OrderStatus.CANCELLED]
            row.session_id = s.id
            row.diners = sum(1 for d in s.diners if d.is_active)
            row.orders = len(live)
            row.orders_in_kitchen = sum(1 for o in live if o.status in KITCHEN_OPEN)
            row.orders_ready = sum(1 for o in live if o.status == OrderStatus.READY)
            row.running_total = _money(sum((Decimal(str(o.subtotal)) for o in live), Decimal("0.00")))
            row.bill_requested_at = s.bill_requested_at
            row.occupied_since = s.opened_at
            row.waiting_since = s.bill_requested_at
        elif t.status == TableStatus.AWAITING_CLEANUP:
            row.waiting_since = last_paid.get(t.id)
        board.append(row)
    return board
