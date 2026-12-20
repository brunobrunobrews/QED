"""Compatibility alias for ``hybrid.mail``."""
import sys
from hybrid import mail as _impl

if __name__ != "__main__":
    sys.modules[__name__] = _impl
