"""Compatibility alias for ``modes.loose.research``."""
import sys
from modes.loose import research as _impl

if __name__ != "__main__":
    sys.modules[__name__] = _impl
