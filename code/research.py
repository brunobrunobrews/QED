"""Compatibility alias for ``modes.tight.research``."""
import sys
from modes.tight import research as _impl

if __name__ != "__main__":
    sys.modules[__name__] = _impl
