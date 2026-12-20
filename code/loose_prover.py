"""Compatibility alias for ``modes.loose.prover``."""
import sys
from modes.loose import prover as _impl

if __name__ != "__main__":
    sys.modules[__name__] = _impl
