"""Compatibility alias for ``modes.tight.cross_pollination``."""
import sys
from modes.tight import cross_pollination as _impl

if __name__ != "__main__":
    sys.modules[__name__] = _impl
