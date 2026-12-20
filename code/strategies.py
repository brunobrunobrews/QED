"""Compatibility alias for ``modes.tight.strategies``."""
import sys
from modes.tight import strategies as _impl

if __name__ != "__main__":
    sys.modules[__name__] = _impl
