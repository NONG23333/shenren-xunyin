# -*- coding: utf-8 -*-
"""Entry point for the standalone Windows build (PyInstaller)."""
import sys

from soundboard import run_standalone

if __name__ == "__main__":
    sys.exit(run_standalone())
