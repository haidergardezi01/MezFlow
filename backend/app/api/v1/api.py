from fastapi import APIRouter
from app.api.v1.endpoints import health, auth, tables, menu, sessions, orders, kds, billing, restaurant, service_requests, reports

api_router = APIRouter()
api_router.include_router(health.router, prefix="", tags=["System"])
api_router.include_router(auth.router, prefix="/auth", tags=["Authentication"])
api_router.include_router(tables.router, prefix="/tables", tags=["Tables & QR Access"])
api_router.include_router(menu.router, prefix="", tags=["Digital Menu & Modifiers"])
api_router.include_router(sessions.router, prefix="/sessions", tags=["Collaborative Sessions & Shared Cart"])
api_router.include_router(orders.router, prefix="/orders", tags=["Orders & Status"])
api_router.include_router(kds.router, prefix="/kds", tags=["Kitchen Display System (KDS)"])

api_router.include_router(billing.router, prefix="", tags=["Billing & Payments"])
api_router.include_router(restaurant.router, prefix="/restaurant", tags=["Restaurant Settings"])
api_router.include_router(service_requests.router, prefix="", tags=["Service Requests"])
api_router.include_router(reports.router, prefix="/reports", tags=["Analytics & Reports"])
