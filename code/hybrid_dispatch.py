"""Compatibility alias for ``hybrid.wakes``."""
import sys
from hybrid import wakes as _impl

sys.modules[__name__] = _impl
