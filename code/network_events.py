"""Compatibility alias for ``hybrid.events``."""
import sys
from hybrid import events as _impl

if __name__ != "__main__":
    sys.modules[__name__] = _impl
