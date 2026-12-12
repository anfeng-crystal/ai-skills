"""Locate or provision the exact Defuddle npm runtime before touching a target."""
from contextlib import contextmanager
import errno
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

DEFUDDLE_ROOT = Path(__file__).resolve().parent / "defuddle-node"
PACKAGE_CLI = Path("node_modules/defuddle/dist/cli.js")


def _usable(node, cli, version):
    """Exercise the CLI and its Markdown dependencies without sending the user's URL."""
    if not cli.is_file():
        return False
    try:
        package = json.loads((cli.parents[1] / "package.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(package, dict) or package.get("version") != version:
        return False
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "article.html"
        source.write_text(
            "<html><head><title>Local article</title></head><body><article>"
            "<p>This local article verifies <strong>Markdown extraction</strong> before use.</p>"
            "</article></body></html>", encoding="utf-8",
        )
        try:
            result = subprocess.run(
                [node, str(cli), "parse", str(source), "--markdown", "--json"],
                capture_output=True, text=True, timeout=20,
            )
            if result.returncode:
                return False
            data = json.loads(result.stdout)
        except (ValueError, subprocess.TimeoutExpired):
            return False
    content = data.get("content") if isinstance(data, dict) else None
    return isinstance(content, str) and "**Markdown extraction**" in content


@contextmanager
def _install_lock(path):
    # OS locks are released if the installing process is interrupted.
    with path.open("a+b") as stream:
        if os.name == "nt":
            import msvcrt
            if path.stat().st_size == 0:
                stream.write(b"0")
                stream.flush()
            stream.seek(0)
            while True:
                try:
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError as exc:
                    if exc.errno not in (errno.EACCES, errno.EAGAIN):
                        raise
                    time.sleep(0.2)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        yield


def require_defuddle_cli(path=None):
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Node.js is required to run Defuddle.")
    candidates = [DEFUDDLE_ROOT / PACKAGE_CLI, DEFUDDLE_ROOT / "dist/cli.js"]
    if path is not None and Path(path) not in candidates and Path(path).is_file():
        return Path(path)
    manifest = DEFUDDLE_ROOT / "package.json"
    version = json.loads(manifest.read_text(encoding="utf-8"))["dependencies"]["defuddle"]
    for installed in candidates:
        if _usable(node, installed, version):
            return installed

    lockfile = DEFUDDLE_ROOT / "package-lock.json"
    digest = hashlib.sha256(lockfile.read_bytes()).hexdigest()[:20]
    cache = Path(os.environ.get("XDG_CACHE_HOME") or os.environ.get("LOCALAPPDATA") or Path.home() / ".cache")
    runtime = cache.resolve() / "multi-search" / "defuddle" / digest
    runtime.mkdir(parents=True, exist_ok=True)
    cli = runtime / PACKAGE_CLI
    ready = runtime / ".ready"
    with _install_lock(runtime / ".install.lock"):
        if ready.is_file() and _usable(node, cli, version):
            return cli
        npm = shutil.which("npm")
        if not npm:
            raise RuntimeError("npm is required to prepare the locked Defuddle runtime.")
        ready.unlink(missing_ok=True)
        shutil.copyfile(lockfile, runtime / "package-lock.json")
        shutil.copyfile(manifest, runtime / "package.json")
        try:
            result = subprocess.run(
                [npm, "ci", "--ignore-scripts", "--include=optional", "--prefer-offline", "--no-audit", "--no-fund"],
                cwd=runtime, capture_output=True, text=True, timeout=180,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("Timed out preparing the locked Defuddle runtime with npm.") from exc
        if result.returncode:
            diagnostic = result.stderr.strip() or f"exit {result.returncode}"
            raise RuntimeError(f"Could not provision the locked Defuddle runtime: {diagnostic}")
        if not _usable(node, cli, version):
            raise RuntimeError(f"Installed Defuddle runtime failed its local Markdown extraction check at {cli}")
        ready.touch()
    return cli
