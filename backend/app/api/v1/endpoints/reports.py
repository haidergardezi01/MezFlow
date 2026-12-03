"""Analytics and operational records (Module 12): dashboard numbers and CSV export.

All figures come from stored orders and payments. Days are counted in Pakistan time.
"""
import csv
import io
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Dict, List, Optional
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_db, require_manager
from app.models.menu import MenuCategory, MenuItem
from app.models.order import Order, OrderItem, OrderStatus
from app.models.payment import Payment
from app.models.user import User

router = APIRouter()

LOCAL_TZ = ZoneInfo("Asia/Karachi")
MAX_DAYS = 366


class Bucket(BaseModel):
    key: str
    label: str
    orders: int = 0
    items: int = 0
    sales: Decimal = Decimal("0.00")
    avg_prep_minutes: Optional[float] = None
    delayed_rate: Optional[float] = None  # 0..1 over orders that finished cooking


class ReportSummary(BaseModel):
    date_from: date
    date_to: date
    category_id: Optional[UUID] = None
    orders: int
    orders_served: int
    orders_cancelled: int
    orders_open: int
    items_sold: int
    food_sales: Decimal          # menu value of non-cancelled orders
    revenue_collected: Decimal   # payments taken (incl. tax and service charge)
    payments: int
    avg_order_value: Optional[Decimal] = None
    avg_prep_minutes: Optional[float] = None       # start of cooking -> ready
    avg_accept_minutes: Optional[float] = None     # placed -> accepted
    delayed_orders: int
    delayed_rate: Optional[float] = None
    by_day: List[Bucket]
    by_category: List[Bucket]
    by_station: List[Bucket]
    top_dishes: List[Bucket]


def _window(date_from: Optional[date], date_to: Optional[date]):
    today = datetime.now(LOCAL_TZ).date()
    date_to = date_to or today
    date_from = date_from or (date_to - timedelta(days=6))
    if date_from > date_to:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="'From' date must be on or before 'To' date.")
    if (date_to - date_from).days >= MAX_DAYS:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Choose a range of one year or less.")
    start = datetime.combine(date_from, time.min, LOCAL_TZ)
    end = datetime.combine(date_to + timedelta(days=1), time.min, LOCAL_TZ)
    return date_from, date_to, start, end


def _minutes(a, b) -> Optional[float]:
    return (b - a).total_seconds() / 60 if a and b else None


def _mean(values: List[float]) -> Optional[float]:
    return round(sum(values) / len(values), 1) if values else None


async def _load(db: AsyncSession, restaurant_id: UUID, start: datetime, end: datetime):
    orders = (await db.execute(
        select(Order)
        .where(Order.restaurant_id == restaurant_id, Order.placed_at >= start, Order.placed_at < end)
        .options(selectinload(Order.items).selectinload(OrderItem.modifiers), selectinload(Order.table))
        .order_by(Order.placed_at)
    )).scalars().all()
    item_ids = {i.item_id for o in orders for i in o.items if i.item_id}
    cat_of: Dict[UUID, UUID] = {}
    if item_ids:
        cat_of = dict((await db.execute(select(MenuItem.id, MenuItem.category_id).where(MenuItem.id.in_(item_ids)))).all())
    cat_names = dict((await db.execute(
        select(MenuCategory.id, MenuCategory.name).where(MenuCategory.restaurant_id == restaurant_id)
    )).all())
    return orders, cat_of, cat_names


def _order_lines(order: Order, cat_of, category_id: Optional[UUID]):
    """Lines of an order, limited to one category when a category filter is set."""
    return [i for i in order.items if category_id is None or cat_of.get(i.item_id) == category_id]


@router.get("/summary", response_model=ReportSummary)
async def summary(
    date_from: Optional[date] = Query(None, alias="from"),
    date_to: Optional[date] = Query(None, alias="to"),
    category_id: Optional[UUID] = None,
    current_user: User = Depends(require_manager()),
    db: AsyncSession = Depends(get_db),
):
    date_from, date_to, start, end = _window(date_from, date_to)
    orders, cat_of, cat_names = await _load(db, current_user.restaurant_id, start, end)
    if category_id and category_id not in cat_names:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Category not found.")

    days: Dict[str, Dict] = {}
    d = date_from
    while d <= date_to:
        days[d.isoformat()] = {"orders": 0, "items": 0, "sales": Decimal("0"), "prep": [], "late": 0, "done": 0}
        d += timedelta(days=1)
    cats = defaultdict(lambda: {"orders": set(), "items": 0, "sales": Decimal("0"), "prep": [], "late": 0, "done": 0})
    stations = defaultdict(lambda: {"orders": set(), "items": 0, "sales": Decimal("0")})
    dishes = defaultdict(lambda: {"orders": set(), "items": 0, "sales": Decimal("0")})

    counted = served = cancelled = open_ = items_sold = delayed = 0
    food = Decimal("0")
    prep_all: List[float] = []
    accept_all: List[float] = []
    finished = 0

    for o in orders:
        lines = _order_lines(o, cat_of, category_id)
        if not lines:
            continue
        counted += 1
        if o.status == OrderStatus.CANCELLED:
            cancelled += 1
            continue
        if o.status == OrderStatus.DISPATCHED:
            served += 1
        elif o.status != OrderStatus.READY:
            open_ += 1
        day = days[o.placed_at.astimezone(LOCAL_TZ).date().isoformat()]
        prep = _minutes(o.preparing_started_at, o.ready_at)
        late = prep is not None and prep > (o.target_prep_minutes or 15)
        if prep is not None:
            finished += 1
            prep_all.append(prep)
            day["prep"].append(prep)
            day["done"] += 1
            if late:
                delayed += 1
                day["late"] += 1
        acc = _minutes(o.placed_at, o.confirmed_at)
        if acc is not None:
            accept_all.append(acc)
        day["orders"] += 1
        seen_cats = set()
        for i in lines:
            value = Decimal(str(i.total_price))
            food += value
            items_sold += i.quantity
            day["items"] += i.quantity
            day["sales"] += value
            cid = cat_of.get(i.item_id)
            ckey = str(cid) if cid else "removed"
            c = cats[ckey]
            c["orders"].add(o.id)
            c["items"] += i.quantity
            c["sales"] += value
            if ckey not in seen_cats and prep is not None:
                c["prep"].append(prep)
                c["done"] += 1
                c["late"] += int(late)
                seen_cats.add(ckey)
            s = stations[i.kitchen_station]
            s["orders"].add(o.id)
            s["items"] += i.quantity
            s["sales"] += value
            dsh = dishes[i.item_name]
            dsh["orders"].add(o.id)
            dsh["items"] += i.quantity
            dsh["sales"] += value

    pay_rows = (await db.execute(
        select(Payment.total_amount).where(
            Payment.restaurant_id == current_user.restaurant_id, Payment.paid_at >= start, Payment.paid_at < end
        )
    )).scalars().all()
    revenue = sum((Decimal(str(p)) for p in pay_rows), Decimal("0"))
    live = counted - cancelled

    def rate(late, done):
        return round(late / done, 3) if done else None

    return ReportSummary(
        date_from=date_from, date_to=date_to, category_id=category_id,
        orders=counted, orders_served=served, orders_cancelled=cancelled, orders_open=open_,
        items_sold=items_sold, food_sales=food.quantize(Decimal("0.01")),
        revenue_collected=revenue.quantize(Decimal("0.01")), payments=len(pay_rows),
        avg_order_value=(food / live).quantize(Decimal("0.01")) if live else None,
        avg_prep_minutes=_mean(prep_all), avg_accept_minutes=_mean(accept_all),
        delayed_orders=delayed, delayed_rate=rate(delayed, finished),
        by_day=[
            Bucket(key=k, label=date.fromisoformat(k).strftime("%a %d %b"), orders=v["orders"], items=v["items"],
                   sales=v["sales"], avg_prep_minutes=_mean(v["prep"]), delayed_rate=rate(v["late"], v["done"]))
            for k, v in days.items()
        ],
        by_category=sorted(
            [Bucket(key=k, label=cat_names.get(UUID(k), "Other") if k != "removed" else "Removed dishes",
                    orders=len(v["orders"]), items=v["items"], sales=v["sales"],
                    avg_prep_minutes=_mean(v["prep"]), delayed_rate=rate(v["late"], v["done"])) for k, v in cats.items()],
            key=lambda b: b.sales, reverse=True,
        ),
        by_station=sorted(
            [Bucket(key=k, label=k.replace("_", " ").title(), orders=len(v["orders"]), items=v["items"], sales=v["sales"])
             for k, v in stations.items()],
            key=lambda b: b.items, reverse=True,
        ),
        top_dishes=sorted(
            [Bucket(key=k, label=k, orders=len(v["orders"]), items=v["items"], sales=v["sales"]) for k, v in dishes.items()],
            key=lambda b: (b.items, b.sales), reverse=True,
        )[:10],
    )


def _cell(value):
    """Stop spreadsheet apps from running text as a formula (names and notes come from diners)."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


CSV_COLUMNS = [
    "order", "date", "time", "table", "status", "items", "dishes", "food_total", "placed_by",
    "accepted_after_min", "prep_minutes", "target_minutes", "delayed", "served_at", "cancel_reason",
]


@router.get("/orders.csv")
async def orders_csv(
    date_from: Optional[date] = Query(None, alias="from"),
    date_to: Optional[date] = Query(None, alias="to"),
    category_id: Optional[UUID] = None,
    current_user: User = Depends(require_manager()),
    db: AsyncSession = Depends(get_db),
):
    """Every order in the range, one row each, for spreadsheets."""
    from app.models.order import OrderStatusHistory
    from app.models.session import Diner

    date_from, date_to, start, end = _window(date_from, date_to)
    orders, cat_of, _ = await _load(db, current_user.restaurant_id, start, end)
    diner_names = {}
    ids = {o.placed_by_diner_id for o in orders if o.placed_by_diner_id}
    if ids:
        diner_names = dict((await db.execute(select(Diner.id, Diner.display_name).where(Diner.id.in_(ids)))).all())
    reasons = {}
    cancelled_ids = [o.id for o in orders if o.status == OrderStatus.CANCELLED]
    if cancelled_ids:
        reasons = dict((await db.execute(
            select(OrderStatusHistory.order_id, OrderStatusHistory.notes).where(
                and_(OrderStatusHistory.order_id.in_(cancelled_ids), OrderStatusHistory.new_status == "CANCELLED"))
        )).all())

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(CSV_COLUMNS)
    for o in orders:
        lines = _order_lines(o, cat_of, category_id)
        if not lines:
            continue
        local = o.placed_at.astimezone(LOCAL_TZ)
        prep = _minutes(o.preparing_started_at, o.ready_at)
        acc = _minutes(o.placed_at, o.confirmed_at)
        w.writerow([_cell(v) for v in [
            o.display_number, local.date().isoformat(), local.strftime("%H:%M"),
            (o.table.name or f"Table {o.table.table_number}") if o.table else "", o.status.value, sum(i.quantity for i in lines),
            "; ".join(f"{i.quantity}x {i.item_name}" + (f" ({', '.join(m.option_name for m in i.modifiers)})" if i.modifiers else "") for i in lines),
            f"{sum(Decimal(str(i.total_price)) for i in lines):.2f}", diner_names.get(o.placed_by_diner_id, ""),
            f"{acc:.1f}" if acc is not None else "", f"{prep:.1f}" if prep is not None else "",
            o.target_prep_minutes or 15, "yes" if prep is not None and prep > (o.target_prep_minutes or 15) else "no",
            o.dispatched_at.astimezone(LOCAL_TZ).strftime("%Y-%m-%d %H:%M") if o.dispatched_at else "",
            reasons.get(o.id, "") or "",
        ]])
    name = f"mezflow-orders-{date_from.isoformat()}-to-{date_to.isoformat()}.csv"
    return StreamingResponse(
        iter(["﻿" + buf.getvalue()]),  # BOM so Excel opens Urdu names correctly
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
