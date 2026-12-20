"""Compatibility alias for ``modes.tight.chair_actions``."""
import sys
from modes.tight import chair_actions as _impl

if __name__ != "__main__":
    sys.modules[__name__] = _impl
