"""Compatibility launcher for installations that still call the Fluxio-era path."""

from launch_neyvia import main


if __name__ == "__main__":
    raise SystemExit(main())
