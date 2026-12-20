"""Compatibility alias for ``modes.tight.research_landscape``."""
import sys
from modes.tight import research_landscape as _impl

if __name__ != "__main__":
    sys.modules[__name__] = _impl
