from __future__ import annotations

from contextlib import contextmanager
import errno
import hashlib
import json
import json
import os
import re
import shutil
import stat
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from kddt_common import KddtError, fail, load_job, load_json, now_text, save_job, save_json


TARGETS = {"static", "legacy-static", "legacy-libs", "lib/biz", "lib/bos", "lib/trd", "lib/cus"}
UPDATER_DIRS = (".kddt-staging", ".kddt-cache", ".kddt-backups")


@contextmanager
def resource_lock(home: Path):
    state = home / ".kddt-staging"
    lock = state / ".resources.lock"
    if state.is_symlink() or lock.is_symlink():
        fail("resource lock path must not be a symlink")
    state.mkdir(exist_ok=True)
    with file_lock(lock):
        yield


@contextmanager
def file_lock(lock: Path, *, wait: bool = False):
    if lock.is_symlink():
        fail("lock path must not be a symlink")
    # Both backends release the lock on close, including after process termination.
    # Keep the lock file in place so every process locks the same file.
    with lock.open("a+b") as stream:
        try:
            if os.name == "nt":
                import msvcrt
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK if wait else msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        except OSError as exc:
            if exc.errno in {errno.EAGAIN, errno.EACCES, errno.EDEADLK}:
                raise KddtError(f"resource update busy: {lock.name}") from exc
            raise
        yield


def _inside(path: Path, root: Path) -> bool:
    return path != root and root in path.parents


def _resource_path(home: Path, path: Path) -> Path:
    """Reject tool state and symlink traversal before any resource mutation."""
    if not _inside(path, home):
        fail("resource path must be below COSMIC_HOME")
    relative = path.relative_to(home)
    top = home / relative.parts[0]
    if (relative.parts[0].startswith(".kddt-")
            or (top.exists() and any((home / name).exists() and top.samefile(home / name)
                                     for name in UPDATER_DIRS))):
        fail("resource archive cannot write updater state")
    cursor = home
    for part in relative.parts:
        cursor /= part
        if cursor.is_symlink():
            fail(f"resource path traverses a symlink: {relative}")
    if not _inside(path.resolve(), home):
        fail(f"resource path escapes COSMIC_HOME: {relative}")
    return path


def _zip_relative(info: zipfile.ZipInfo) -> Path:
    name = info.filename
    path = PurePosixPath(name)
    if (not path.parts or path.is_absolute() or ".." in path.parts or "\\" in name
            or PureWindowsPath(name).drive or any(":" in part for part in path.parts)):
        fail(f"unsafe zip entry: {name}")
    if stat.S_ISLNK(info.external_attr >> 16):
        fail(f"zip symlink is not a resource file: {name}")
    return Path(*path.parts)


def _destination(home: Path, target: str, relative: Path) -> tuple[Path, Path]:
    parts = relative.parts
    if target == "legacy-libs":
        if parts[:2] == ("cosmic", "apppackage-cosmic"):
            component = home / "mservice-cosmic" / "lib"
            return component.joinpath(*parts[2:]), component
        if parts[:2] == ("mservice-cosmic", "lib"):
            component = home / "mservice-cosmic" / "lib"
            return home / relative, component
        return home / relative, home / parts[0]
    if target in {"static", "legacy-static"}:
        component = home / "static-file-service"
        if target == "legacy-static":
            if parts[:2] == ("webapp", "static-file-service"):
                parts = parts[2:]
            elif parts[:1] == ("static-file-service",):
                parts = parts[1:]
        return component.joinpath(*parts), component
    component = home / "mservice-cosmic" / "lib" / target.split("/", 1)[1]
    return component / relative, component


def _validate_job(job_file: Path, job: dict[str, Any]) -> tuple[Path, Path]:
    if (job.get("status") != "completed" or job.get("backup_dir")
            or job.get("phase") in {"applying", "apply_failed", "applied"} or job.get("cancel_requested")):
        fail(f"job is not ready to apply: {job.get('status')}")
    for key in ("job_id", "cosmic_home", "job_dir", "job_file"):
        if not isinstance(job.get(key), str) or not job[key]:
            fail(f"job is missing {key}")
    home = Path(job["cosmic_home"]).expanduser().resolve()
    stage = Path(job["job_dir"]).resolve()
    if (not home.is_dir() or not _inside(stage, home / ".kddt-staging")
            or stage / "job.json" != job_file.resolve()
            or Path(job["job_file"]).resolve() != job_file.resolve()):
        fail("job paths do not match this COSMIC_HOME staging job")
    if not isinstance(job.get("items"), list) or not job["items"]:
        fail("job contains no resource items")
    return home, stage


def _verify_digest(stream: Any, item: dict[str, Any]) -> None:
    expected = item.get("sha256")
    md5 = item.get("md5", "")
    if not isinstance(expected, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", expected):
        fail("resource item is missing a valid recorded SHA256")
    if not isinstance(md5, str) or (md5 and not re.fullmatch(r"[a-fA-F0-9]{32}", md5)):
        fail("resource item has an invalid MD5")
    sha_hash, md5_hash = hashlib.sha256(), hashlib.md5()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        sha_hash.update(chunk)
        md5_hash.update(chunk)
    if sha_hash.hexdigest() != expected.lower() or (md5 and md5_hash.hexdigest() != md5.lower()):
        fail("staged resource digest does not match the verified job")
    stream.seek(0)


def _check_destination_names(writes: list, home: Path, prepared: Path) -> None:
    """Let the destination volume's naming rules detect aliases in the plan."""
    mirror = prepared / "destination-names"
    mirror.mkdir()
    for name in UPDATER_DIRS:
        (mirror / name).mkdir()
    device = mirror.stat().st_dev
    for source, destination in writes:
        existing = destination
        while not existing.exists():
            existing = existing.parent
        if existing.stat().st_dev != device:
            fail("resource targets and staging must use the same filesystem for path verification")
        candidate = mirror / destination.relative_to(home)
        top = mirror / destination.relative_to(home).parts[0]
        if top.exists() and any(top.samefile(mirror / name) for name in UPDATER_DIRS):
            fail("resource archive cannot alias updater state")
        try:
            candidate.parent.mkdir(parents=True, exist_ok=True)
            if source is None:
                candidate.mkdir(exist_ok=True)
            else:
                # Exclusive creation detects case/Unicode aliases on this volume,
                # while retaining distinct names on a case-sensitive volume.
                with candidate.open("xb"):
                    pass
        except OSError as exc:
            raise KddtError(f"resource paths conflict on the target filesystem: {destination.relative_to(home)}") from exc


def _check_library_file(stream: Any, suffix: str) -> None:
    """Individual library files keep their original bytes, including JAR containers."""
    try:
        if suffix == ".jar" or re.fullmatch(r"\.zipback[0-9]{4}", suffix):
            # A dated ZIP backup must never contribute its old JARs to the classpath.
            with zipfile.ZipFile(stream) as jar:
                if not any(not entry.is_dir() for entry in jar.infolist()) or jar.testzip() is not None:
                    fail("invalid standalone library archive")
                if suffix == ".jar" and not any(name == "META-INF/MANIFEST.MF" or name.endswith(".class")
                                                for name in jar.namelist()):
                    fail("invalid standalone JAR")
        elif suffix in {".xml", ".lib"} or re.fullmatch(r"\.back[0-9]{4}", suffix):
            ET.parse(stream)
        elif suffix == ".json":
            json.load(stream)
        else:
            fail("unsupported library entry; review the manifest before applying")
    except (ET.ParseError, ValueError, zipfile.BadZipFile, LookupError) as exc:
        raise KddtError("invalid standalone library file") from exc
    stream.seek(0)


def _prepare(job: dict[str, Any], home: Path, stage: Path, prepared: Path) -> tuple[list, list[Path]]:
    writes: list[tuple[Path | None, Path]] = []
    components: set[Path] = set()
    file_destinations: set[Path] = set()
    for index, item in enumerate(job["items"]):
        if not isinstance(item, dict) or item.get("target") not in TARGETS or item.get("status") != "downloaded":
            fail("resource item has an invalid target or download status")
        if not isinstance(item.get("staged_path"), str) or not item["staged_path"]:
            fail("resource item is missing its staged file")
        staged = Path(item["staged_path"]).resolve()
        if not _inside(staged, stage / "downloads") or not staged.is_file():
            fail("staged resource file is missing or outside job downloads")
        files = 0
        with staged.open("rb") as stream:
            _verify_digest(stream, item)
            library = job.get("manifest_type") == "update.json" and item["target"].startswith("lib/")
            if library and (item.get("type") != item["target"].split("/")[1]
                            or item.get("name") != staged.name or re.search(r"[\\:]", staged.name)):
                fail("library entry does not match its staged file or target")
            if library and staged.suffix.lower() != ".zip":
                if not item.get("md5"):
                    fail("a standalone library file needs a manifest digest")
                _check_library_file(stream, staged.suffix.lower())
                destination, component = _destination(home, item["target"], Path(staged.name))
                _resource_path(home, destination)
                if destination in file_destinations:
                    fail("duplicate standalone library destination")
                file_destinations.add(destination)
                components.add(component)
                local = prepared / f"{index}-file"
                with local.open("xb") as output:
                    shutil.copyfileobj(stream, output)
                writes.append((local, destination))
                continue
            with zipfile.ZipFile(stream) as archive:
                entries = [(info, _zip_relative(info)) for info in archive.infolist()]
                # MC module ZIPs can wrap flat classpath entries in a directory named after the ZIP.
                wrapped = (library and all(path.parts[0] == staged.stem and (info.is_dir() or len(path.parts) > 1)
                                           for info, path in entries)
                           and any(len(path.parts) == 2 and path.suffix.lower() == ".jar"
                                   for info, path in entries if not info.is_dir()))
                for ordinal, (info, relative) in enumerate(entries):
                    if wrapped:
                        if info.is_dir() and len(relative.parts) == 1:
                            continue
                        relative = Path(*relative.parts[1:])
                    if library and not info.is_dir() and relative.suffix.lower() == ".jar" and len(relative.parts) > 1:
                        fail("unresolved nested library JAR; review its module layout")
                    # Wrapper directories have no independent resource semantics.
                    if info.is_dir() and ((item["target"] == "legacy-libs" and relative.parts == ("cosmic",))
                            or (item["target"] == "legacy-static" and relative.parts == ("webapp",))):
                        continue
                    destination, component = _destination(home, item["target"], relative)
                    _resource_path(home, destination)
                    _resource_path(home, component)
                    components.add(component)
                    if info.is_dir():
                        writes.append((None, destination))
                        continue
                    if destination in file_destinations:
                        fail(f"resource packages contain a duplicate file: {destination.relative_to(home)}")
                    file_destinations.add(destination)
                    local = prepared / f"{index}-{ordinal}"
                    with archive.open(info) as source, local.open("wb") as output:
                        shutil.copyfileobj(source, output)
                    mode = (info.external_attr >> 16) & 0o777
                    if mode:
                        local.chmod(mode)
                    writes.append((local, destination))
                    files += 1
        if not files:
            fail("resource ZIP contains no files")
    _check_destination_names(writes, home, prepared)
    # Keep one recovery unit when legacy and modern entries overlap.
    roots = [path for path in sorted(components) if not any(parent in components for parent in path.parents)]
    return writes, roots


def _check_live_targets(home: Path, writes: list) -> None:
    file_destinations = {destination for source, destination in writes if source is not None}
    for source, destination in writes:
        _resource_path(home, destination)
        if ((source is not None and destination.is_dir())
                or (source is None and (destination.is_file() or destination in file_destinations))):
            fail(f"resource file/directory conflict: {destination.relative_to(home)}")
        for parent in destination.parents:
            if parent == home:
                break
            if parent in file_destinations or (parent.exists() and not parent.is_dir()):
                fail(f"resource parent is not a directory: {parent.relative_to(home)}")


def _backup(home: Path, components: list[Path]) -> Path:
    root = home / ".kddt-backups"
    if root.is_symlink():
        fail("backup directory must not be a symlink")
    root.mkdir(parents=True, exist_ok=True)
    backup_dir = Path(tempfile.mkdtemp(prefix="apply-", dir=root))
    manifest: dict[str, Any] = {"created_at": now_text(), "cosmic_home": str(home), "components": []}
    for target in components:
        _resource_path(home, target)
        destination = backup_dir / "files" / target.relative_to(home)
        if _inside(destination, target) or target == destination:
            fail("backup destination must not be inside its source")
        component = {"target": str(target), "backup": str(destination), "existed": target.exists()}
        manifest["components"].append(component)
        if target.is_dir():
            shutil.copytree(target, destination, symlinks=True)
        elif target.exists():
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, destination)
    save_json(backup_dir / "backup.json", manifest)
    return backup_dir


def apply_job(job_file: Path) -> None:
    job = load_job(job_file)
    home, stage = _validate_job(job_file, job)
    with tempfile.TemporaryDirectory(prefix="apply-verify-", dir=stage) as temporary:
        # Fully read each archive before locking the live resources.
        try:
            writes, components = _prepare(job, home, stage, Path(temporary))
        except Exception as exc:
            with resource_lock(home):
                if load_job(job_file) == job:
                    job.update(status="failed", phase="verification_failed", error=str(exc))
                    save_job(job)
            raise KddtError(str(exc)) from exc

        with resource_lock(home):
            if load_job(job_file) != job:
                fail("job changed during verification; check its status before retrying")
            backup_dir = None
            try:
                _check_live_targets(home, writes)
                backup_dir = _backup(home, components)
                job.update(backup_dir=str(backup_dir), status="applying", phase="applying")
                save_job(job)
                for source, destination in writes:
                    if source is None:
                        destination.mkdir(parents=True, exist_ok=True)
                    else:
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(source, destination)
                job.update(status="applied", phase="applied")
                job.pop("error", None)
                save_job(job)
            except Exception as exc:
                message = str(exc)
                phase = "verification_failed"
                if backup_dir is not None:
                    message = f"{exc}. To restore the previous resources, use update-env rollback --cosmic-home {json.dumps(str(home), ensure_ascii=False)} --backup {json.dumps(str(backup_dir), ensure_ascii=False)}"
                    phase = "apply_failed"
                job.update(status="failed", phase=phase, error=message)
                save_job(job)
                raise KddtError(message) from exc
    print(json.dumps({"ok": True, "job_id": job["job_id"], "backup_dir": str(backup_dir)}, ensure_ascii=False, indent=2))


def rollback_backup(backup_dir: Path) -> None:
    backup_dir = backup_dir.resolve()
    manifest = load_json(backup_dir / "backup.json")
    if not isinstance(manifest.get("components"), list) or not manifest["components"]:
        fail("backup manifest contains no components")
    # Previously written manifests locate their home through this standard directory.
    fallback = backup_dir.parent.parent if backup_dir.parent.name == ".kddt-backups" else None
    home_value = manifest.get("cosmic_home") or fallback
    if not home_value:
        fail("backup manifest does not identify COSMIC_HOME")
    home = Path(home_value).resolve()
    if not _inside(backup_dir, home / ".kddt-backups"):
        fail("backup is outside this COSMIC_HOME backup directory")
    with resource_lock(home):
        # A previous attempt may have moved resources even if it never returned.
        if any(backup_dir.glob("replaced-*")):
            fail("rollback already started; reconcile the backup, replaced files and live resources")
        _restore_components(home, backup_dir, manifest["components"])
    print(json.dumps({"ok": True, "backup_dir": str(backup_dir)}, ensure_ascii=False, indent=2))


def _restore_components(home: Path, backup_dir: Path, components: list) -> None:
    checked = []
    for component in components:
        if (not isinstance(component, dict) or not isinstance(component.get("target"), str)
                or not isinstance(component.get("backup"), str) or not isinstance(component.get("existed"), bool)):
            fail("backup component is incomplete")
        target = _resource_path(home, Path(component["target"]))
        backup = Path(component["backup"])
        if not _inside(backup.resolve(), backup_dir / "files") or backup.is_symlink():
            fail("backup component source is outside the backup files directory")
        if component["existed"] and not backup.exists():
            fail("backup component is missing; no resources were moved")
        if target == backup_dir or _inside(backup_dir, target):
            fail("cannot roll back a root containing the active backup")
        checked.append((target, backup, component["existed"]))
    if any(a != b and _inside(a, b) for a, _, _ in checked for b, _, _ in checked):
        fail("backup components overlap")
    replaced = Path(tempfile.mkdtemp(prefix="replaced-", dir=backup_dir))
    for target, backup, existed in checked:
        if target.exists():
            held = replaced / target.relative_to(home)
            held.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(target), str(held))
        if existed:
            if backup.is_dir():
                shutil.copytree(backup, target, symlinks=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(backup, target)
