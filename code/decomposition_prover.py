"""CLI entrypoint and compatibility alias for ``modes.tight.prover``."""
import sys
from modes.tight import prover as _impl

if __name__ == "__main__":
    if hasattr(_impl, 'main'):
        raise SystemExit(_impl.main())
else:
    sys.modules[__name__] = _impl
