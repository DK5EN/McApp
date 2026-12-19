"""Registers every SSEManager router on the app (split from `sse_handler._create_app`)."""

from typing import TYPE_CHECKING, Any

from .acks import build_acks_router
from .applink import build_applink_router
from .classifier import build_classifier_router
from .deploy import build_deploy_router
from .internet_feed import build_internet_feed_router
from .labels import build_labels_router
from .linkcheck import build_linkcheck_router
from .mc5 import build_mc5_router
from .monitor import build_monitor_router
from .node_admin import build_node_admin_router
from .prefs import build_prefs_router
from .push import build_push_router
from .qrz import build_qrz_router
from .stalls import build_stalls_router
from .station import build_station_router
from .stream import build_stream_router
from .uptime import build_uptime_router
from .weather import build_weather_router

if TYPE_CHECKING:
    from ..sse_handler import SSEManager
    from ..weblite import FastAPI


def include_all_routers(app: "FastAPI", manager: "SSEManager", version: str) -> None:
    """Same routers, same order as before the split; App Link last."""
    origins = lambda: manager.node_admin_allowed_origins  # noqa: E731 - shared by three guards
    app.include_router(build_stream_router(manager, version))
    app.include_router(build_prefs_router(manager))
    app.include_router(build_classifier_router(manager))
    app.include_router(build_weather_router(manager))
    app.include_router(build_deploy_router(manager))
    app.include_router(build_push_router(manager))
    app.include_router(build_qrz_router(manager))
    app.include_router(build_labels_router(manager))
    app.include_router(build_node_admin_router(manager, origins))
    app.include_router(build_internet_feed_router(manager, origins))
    app.include_router(build_linkcheck_router(manager))
    app.include_router(build_monitor_router(manager))
    app.include_router(build_uptime_router(manager))
    app.include_router(build_acks_router(manager))
    app.include_router(build_stalls_router(manager))
    app.include_router(build_station_router(manager))
    if manager.applink_service is not None:
        app.include_router(build_applink_router(manager.applink_service, _ble(manager), origins))
    if manager.mc5_service is not None:
        app.include_router(build_mc5_router(manager.mc5_service, origins))


def _ble(manager: "SSEManager") -> Any:
    router = manager.message_router
    return lambda: router.get_protocol("ble_client") if router else None
