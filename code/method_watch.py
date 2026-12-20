"""Compatibility alias for ``hybrid.method_watch``."""
import sys
from hybrid import method_watch as _impl

if __name__ != "__main__":
    sys.modules[__name__] = _impl
