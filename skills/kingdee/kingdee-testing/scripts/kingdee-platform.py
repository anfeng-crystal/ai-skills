#!/usr/bin/env python3
"""Compatibility entry point. Keep the caller's working directory and arguments."""
from pathlib import Path

_entry = Path(__file__).resolve().parents[2] / "kingdee-platform" / "scripts" / "kingdee-platform.py"
if not _entry.is_file():
    raise SystemExit("请在 kingdee-testing 同级安装 kingdee-platform 后再运行此命令")
# The original module is also imported by path. Its functions must share our globals.
__file__ = str(_entry)
exec(compile(_entry.read_bytes(), __file__, "exec"), globals())
