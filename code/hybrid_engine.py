"""Compatibility alias for ``hybrid.loop``."""
import sys
from hybrid import loop as _impl

sys.modules[__name__] = _impl
