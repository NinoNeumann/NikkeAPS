"""Compatibility entry point for the one-click collector."""

from nikkeaps.extraction.oneclick import cli as main


if __name__ == "__main__":
    raise SystemExit(main())
