"""Compatibility shim for watcher effort policy (canonical home: ``hybrid.wakes``)."""
from hybrid.wakes import (  # noqa: F401
    WATCHER_ROLES as ROLES,
    choose_effort as choose,
    effort_policy as policy,
    effort_reading as reading,
)
