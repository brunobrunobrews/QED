"""Compatibility alias for ``modes.tight.investigations``."""
import sys
from modes.tight import investigations as _impl

if __name__ != "__main__":
    sys.modules[__name__] = _impl
