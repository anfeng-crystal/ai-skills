#!/usr/bin/env python3
"""Compatibility entry point for kingdee-menu.py."""
from pathlib import Path
import runpy

if __name__ == "__main__":
    runpy.run_path(str(Path(__file__).resolve().with_name("kingdee-menu.py")), run_name="__main__")
