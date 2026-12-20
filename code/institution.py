"""Compatibility alias for ``modes.tight.institution``."""
import sys
from modes.tight import institution as _impl

if __name__ != "__main__":
    sys.modules[__name__] = _impl
