"""Compatibility alias for ``store.jobs``."""
import sys
from store import jobs as _impl

sys.modules[__name__] = _impl
