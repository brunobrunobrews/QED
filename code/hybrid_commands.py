"""Compatibility alias for ``hybrid.commands``."""
import sys
from hybrid import commands as _impl

sys.modules[__name__] = _impl
