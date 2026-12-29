#!/usr/bin/env python3
"""Compatibility entry point. Keep the caller's working directory and arguments."""
from pathlib import Path

_root = Path(__file__).resolve().parents[1]
_base = _root / "runtime" if (_root / "runtime/kingdee-platform").is_dir() else _root.parent
_entry = _base / "kingdee-platform" / "scripts" / "kingdee-platform.py"
if not _entry.is_file():
    raise SystemExit("缺少平台运行文件，请恢复完整的 kingdee-testing 目录")
# The original module is also imported by path. Its functions must share our globals.
__file__ = str(_entry)
exec(compile(_entry.read_bytes(), __file__, "exec"), globals())
