"""Keep the windowless collector accessible from its existing launcher."""

from nikkeaps.legacy_launcher import main


if __name__ == "__main__":
    raise SystemExit(main())
