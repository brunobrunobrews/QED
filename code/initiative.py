"""Compatibility alias for ``hybrid.initiative``."""
import sys
from hybrid import initiative as _impl

if __name__ != "__main__":
    sys.modules[__name__] = _impl
