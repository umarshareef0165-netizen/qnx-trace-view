"""Allow ``python -m qnx_trace_view``."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
