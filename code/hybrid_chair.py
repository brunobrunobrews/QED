"""Compatibility alias for ``modes.tight.hybrid_chair``."""
import sys
from modes.tight import hybrid_chair as _impl

if __name__ != "__main__":
    sys.modules[__name__] = _impl
