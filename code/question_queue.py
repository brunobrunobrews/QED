"""Compatibility alias for ``store.questions``."""
import sys
from store import questions as _impl

sys.modules[__name__] = _impl
