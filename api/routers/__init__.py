"""Modular FastAPI routers for Carbon Coach API."""

from api.routers.admin import router as admin_router
from api.routers.analytics import router as analytics_router
from api.routers.chat import router as chat_router
from api.routers.system import router as system_router

__all__ = ["system_router", "chat_router", "analytics_router", "admin_router"]
