"""Fail-closed, tenant-scoped AFE event intake (local/staging preview)."""

from .service import EventGateway, GatewayError
from .store import EventStore

__all__ = ["EventGateway", "EventStore", "GatewayError"]
