"""Compatibility alias for ``modes.tight.pipeline_advice``."""
import sys
from modes.tight import pipeline_advice as _impl

if __name__ != "__main__":
    sys.modules[__name__] = _impl
