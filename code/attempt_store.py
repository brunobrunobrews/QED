"""Compatibility alias for ``modes.tight.attempt_store``."""
import sys
from modes.tight import attempt_store as _impl

if __name__ != "__main__":
    sys.modules[__name__] = _impl
