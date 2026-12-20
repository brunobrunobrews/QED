"""Compatibility alias for ``modes.tight.selection``."""
import sys
from modes.tight import selection as _impl

if __name__ != "__main__":
    sys.modules[__name__] = _impl
