"""Compatibility alias for ``modes.tight.lightbulb``."""
import sys
from modes.tight import lightbulb as _impl

if __name__ != "__main__":
    sys.modules[__name__] = _impl
