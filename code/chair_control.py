"""Compatibility alias for ``modes.tight.chair_control``."""
import sys
from modes.tight import chair_control as _impl

if __name__ != "__main__":
    sys.modules[__name__] = _impl
