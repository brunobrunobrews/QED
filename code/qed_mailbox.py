"""CLI entrypoint and compatibility alias for ``hybrid.mailbox``."""
import sys
from hybrid import mailbox as _impl

if __name__ == "__main__":
    _impl.main()
else:
    sys.modules[__name__] = _impl
