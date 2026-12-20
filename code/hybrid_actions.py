"""Compatibility alias for ``hybrid.actions``."""
import sys
from hybrid import actions as _impl

if __name__ != "__main__":
    sys.modules[__name__] = _impl
