"""Compatibility alias for ``modes.tight.branches``."""
import sys
from modes.tight import branches as _impl

if __name__ != "__main__":
    sys.modules[__name__] = _impl
