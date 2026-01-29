"""API module - FastAPI endpoints for Alert Intelligence."""

from src.api.routes import app, create_app

__all__ = [
    "app",
    "create_app",
]
