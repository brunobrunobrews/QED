"""Compatibility alias for ``modes.tight.repair_comparison``."""
import sys
from modes.tight import repair_comparison as _impl

if __name__ != "__main__":
    sys.modules[__name__] = _impl
