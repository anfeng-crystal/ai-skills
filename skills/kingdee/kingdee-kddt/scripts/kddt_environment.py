from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from kddt_common import (KddtError, detect_project, fail, load_job, md5_file, normalize_url,
                         now_id, now_text, save_job, sha256_file)
from kddt_resources import apply_job, file_lock, rollback_backup


def http_get(url: str, timeout: int = 20) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "kingdee-cosmic-devtools/0.1"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def url_join(base: str, *parts: str) -> str:
    cleaned = [base.rstrip("/")]
    cleaned.extend(part.strip("/") for part in parts if part)
    return "/".join(cleaned)


def job_root(cosmic_home: Path) -> Path:
    return cosmic_home / ".kddt-staging"


def job_path(cosmic_home: Path, job_id: str) -> Path:
    return job_root(cosmic_home) / job_id / "job.json"


def latest_job_file(cosmic_home: Path, *, unique: bool = False) -> Path:
    root = job_root(cosmic_home)
    candidates = sorted(root.glob("*/job.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not candidates:
        fail(f"no jobs found under {root}")
    if unique and len(candidates) > 1:
        fail("multiple jobs; select the reviewed job with --job-id or --job-file")
    return candidates[0]


def resolve_cosmic_home(args: argparse.Namespace, project: Path | None = None) -> Path:
    value = args.cosmic_home or ""
    if not value and project:
        value = detect_project(project).get("cosmic_home", "")
    if not value:
        value = os.environ.get("COSMIC_HOME", "")
    if not value:
        fail("COSMIC_HOME is required; pass --cosmic-home or configure project gradle.properties")
    return Path(value).expanduser().resolve()


def resolve_res_url(args: argparse.Namespace, project: Path | None = None) -> str:
    value = args.res_url or ""
    if not value and project:
        value = detect_project(project).get("res_url", "")
    if not value:
        fail("resource URL is required; pass --res-url or configure cosmic.json")
    return normalize_url(value)


def checked_job(path: Path, home: Path | None = None) -> dict[str, Any]:
    path = path.resolve()
    home = home or path.parent.parent.parent
    if path.parent.parent != job_root(home) or path.name != "job.json":
        fail("job is outside the selected COSMIC_HOME")
    job = load_job(path)
    if (job.get("job_id") != path.parent.name or job.get("cosmic_home") != str(home)
            or job.get("job_dir") != str(path.parent) or job.get("job_file") != str(path)):
        fail("job paths do not match the selected staging job")
    return job


def validate_item(item: dict[str, Any]) -> None:
    name = item.get("name")
    if (not isinstance(name, str) or name in ("", ".", "..") or re.search(r"[\\/:\x00]", name)
            or item.get("type") not in {"web", "biz", "bos", "trd", "cus", "package"}):
        fail("invalid resource filename or type")
    digest = item.get("md5", "")
    if not isinstance(digest, str) or (digest and not re.fullmatch(r"[a-fA-F0-9]{32}", digest)):
        fail("invalid resource MD5")


def _manifest_directory(base: str, path: str) -> str:
    """MC supplies origin-relative HTTP paths. Local feeds stay under their root."""
    if not isinstance(path, str):
        fail("invalid resource path")
    decoded = urllib.parse.unquote(path)
    if (decoded.startswith("//") or ".." in decoded.split("/")
            or re.search(r"[\\:?#%\x00-\x1f]", decoded)):
        fail("invalid resource path")
    origin = urllib.parse.urlsplit(base)
    if path.startswith("/") and origin.scheme in {"http", "https"}:
        base = origin._replace(path="", query="", fragment="").geturl()
    return url_join(base, urllib.parse.quote(decoded, safe="/-._~"))


def parse_update_json(base_url: str, data: bytes) -> list[dict[str, Any]]:
    payload = json.loads(data.decode("utf-8"))
    items: list[dict[str, Any]] = []
    webapp = payload.get("webapp") or {}
    web_path = _manifest_directory(base_url, webapp.get("path") or "")
    for name, md5 in (webapp.get("files") or {}).items():
        items.append({"name": name, "type": "web", "target": "static", "md5": md5,
                      "url": url_join(web_path, urllib.parse.quote(name))})
    appstore = payload.get("appstore") or {}
    app_path = _manifest_directory(base_url, appstore.get("path") or "")
    for lib_type in ("biz", "bos", "trd", "cus"):
        for name, md5 in (appstore.get(lib_type) or {}).items():
            items.append({"name": name, "type": lib_type, "target": f"lib/{lib_type}", "md5": md5,
                          "url": url_join(app_path, lib_type, urllib.parse.quote(name))})
    if not items:
        fail("update.json contains no downloadable items")
    for item in items:
        validate_item(item)
    return items


def parse_update_md5(base_url: str) -> list[dict[str, Any]]:
    mc_style = "appstore" in base_url
    if mc_style:
        packages = [("cosmic.zip", "legacy-libs"), ("webapp.zip", "legacy-static")]
    else:
        packages = [("apppackage-cosmic.zip", "legacy-libs"), ("static-file-service.zip", "legacy-static")]
    return [{"name": name, "type": "package", "target": target, "md5": "", "url": url_join(base_url, name)} for name, target in packages]


def prepare_manifest(job: dict[str, Any]) -> None:
    base_url = normalize_url(job["res_url"])
    try:
        data = http_get(url_join(base_url, "update.json"))
    except urllib.error.URLError as exc:
        # Only an unavailable endpoint justifies the weaker package-level format.
        if getattr(exc, "code", None) not in (403, 404) and not isinstance(exc.reason, FileNotFoundError):
            raise
        if isinstance(exc, urllib.error.HTTPError):
            exc.close()
        marker = http_get(url_join(base_url, "update.md5")).decode("utf-8").strip()
        if not marker:
            fail("empty update.md5")
        job.update(manifest_type="update.md5", remote_update_md5=marker,
                   manifest_warning="update.json unavailable", items=parse_update_md5(base_url))
    else:
        job.update(manifest_type="update.json", items=parse_update_json(base_url, data))


def download_with_resume(url: str, dest: Path, expected_md5: str = "", timeout: int = 60) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and (not expected_md5 or md5_file(dest).lower() == expected_md5.lower()):
        return
    part = dest.with_name(dest.name + ".part")
    existing = part.stat().st_size if part.exists() else 0
    headers = {"User-Agent": "kingdee-cosmic-devtools/0.1"}
    if existing:
        headers["Range"] = f"bytes={existing}-"
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            offset = 0
            total = None
            if response.getcode() == 206:
                match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", response.headers.get("Content-Range", ""))
                if not match or int(match[1]) != existing or int(match[2]) + 1 != int(match[3]):
                    fail("unexpected download range; partial file was not extended")
                offset, total = existing, int(match[3])
            length = response.headers.get("Content-Length")
            with part.open("ab" if offset else "wb") as out:
                shutil.copyfileobj(response, out, length=1024 * 1024)
            size = part.stat().st_size
            if (not size or (length is not None and size != offset + int(length))
                    or (total is not None and size != total)):
                fail("incomplete download; inspect partial file before resume")
    except urllib.error.HTTPError as exc:
        exc.close()
        if exc.code != 416 or not expected_md5 or not part.exists():
            raise
    if expected_md5 and md5_file(part).lower() != expected_md5.lower():
        part.replace(dest.with_name(dest.name + ".mismatch"))
        fail("md5 mismatch after download; inspect .mismatch before retrying")
    part.replace(dest)


def _checkpoint(job: dict[str, Any]) -> bool:
    # Serialize just the manifest write with cancel, never the network transfer.
    path = Path(job["job_file"])
    with file_lock(path.with_name(".state.lock"), wait=True):
        if load_job(path).get("cancel_requested"):
            job.update(cancel_requested=True, status="canceled", phase="canceled")
        save_job(job)
        return job["status"] != "canceled"


def _stage_item(job: dict[str, Any], item: dict[str, Any]) -> None:
    validate_item(item)
    cache = Path(job["cosmic_home"]) / ".kddt-cache"
    stage = Path(job["job_dir"]) / "downloads" / item["type"]
    # A URL alone cannot identify a legacy package across separate updates.
    key = item["url"] + ("#" + job["job_id"] if not item.get("md5") else "")
    cache_file = cache / (hashlib.sha256(key.encode()).hexdigest()[:16] + "-" + item["name"])
    staged = stage / item["name"]
    part = cache_file.with_name(cache_file.name + ".part")
    if any(p.resolve() != p for p in (cache_file, part, staged)):
        fail("download paths must not traverse symlinks")
    cache.mkdir(exist_ok=True)
    stage.mkdir(parents=True, exist_ok=True)
    with file_lock(cache_file.with_name(cache_file.name + ".lock")):
        download_with_resume(item["url"], cache_file, item.get("md5", ""))
        shutil.copy2(cache_file, staged)
    item.update(cache_path=str(cache_file), staged_path=str(staged), sha256=sha256_file(staged),
                status="downloaded")


def worker_run(job_file: Path) -> None:
    job_file = job_file.resolve()
    checked_job(job_file)
    with file_lock(job_file.with_name(".worker.lock")):
        job = checked_job(job_file)
        if job.get("status") != "pending" or job.get("backup_dir"):
            fail("job is not pending; check status before continuing")
        try:
            job.pop("error", None)
            job.update(status="running", phase="manifest")
            if not _checkpoint(job):
                return
            if not job.get("items"):
                prepare_manifest(job)
            for item in job["items"]:
                item["status"] = "downloading"
                job["phase"] = f"download:{item['name']}"
                if not _checkpoint(job):
                    return
                _stage_item(job, item)
                if not _checkpoint(job):
                    return
            job.update(status="completed", phase="ready_to_apply")
            _checkpoint(job)
        except Exception as exc:
            # Do not persist HTTP exception bodies, signed URLs or private paths.
            message = str(exc) if isinstance(exc, KddtError) else type(exc).__name__
            if isinstance(exc, urllib.error.HTTPError):
                exc.close()
                message = f"HTTP {exc.code}"
            job.update(status="failed", error=message)
            _checkpoint(job)
            raise KddtError(message) from exc


def prepare_resume(path: Path) -> dict[str, Any]:
    with file_lock(path.with_name(".worker.lock")), file_lock(path.with_name(".state.lock"), wait=True):
        job = checked_job(path)
        if (job.get("status") not in {"pending", "running", "failed", "canceled"}
                or job.get("backup_dir") or job.get("phase") in {"applying", "applied", "apply_failed"}):
            fail("only interrupted downloads can resume; reconcile resources and backup first")
        job.update(cancel_requested=False, status="pending", phase="resuming")
        job.pop("error", None)
        save_job(job)
        return job


def public_status(job: dict[str, Any]) -> dict[str, Any]:
    # A private job file needs its original source for resume. Console output does not.
    result = dict(job)
    for key in ("res_url", "remote_update_md5"):
        if result.get(key):
            result[key] = "[redacted]"
    for key in ("manifest_warning", "error"):
        if result.get(key):
            result[key] = re.sub(r"(?i)\b(?:https?|file)://\S+", "[redacted]", result[key])
    result["items"] = [dict(item, url="[redacted]") if "url" in item else item for item in job["items"]]
    return result


def create_job(args: argparse.Namespace) -> dict[str, Any]:
    project = Path(args.project).expanduser().resolve() if args.project else None
    cosmic_home = resolve_cosmic_home(args, project)
    res_url = resolve_res_url(args, project)
    root = job_root(cosmic_home)
    if root.is_symlink():
        fail("staging root must not be a symlink")
    root.mkdir(parents=True, exist_ok=True)
    jdir = Path(tempfile.mkdtemp(prefix=now_id() + "-", dir=root))
    job_id = jdir.name
    job = {
        "job_id": job_id,
        "status": "pending",
        "phase": "created",
        "created_at": now_text(),
        "updated_at": now_text(),
        "project": str(project) if project else "",
        "cosmic_home": str(cosmic_home),
        "res_url": res_url,
        "job_dir": str(jdir),
        "job_file": str(jdir / "job.json"),
        "items": [],
    }
    save_job(job)
    return job


def spawn_worker(job: dict[str, Any]) -> None:
    log_path = Path(job["job_dir"]) / "worker.log"
    if log_path.is_symlink():
        fail("worker log must not be a symlink")
    with file_lock(log_path.with_name(".state.lock"), wait=True):
        current = checked_job(Path(job["job_file"]))
        current["worker_log"] = str(log_path)
        save_job(current)
    with log_path.open("ab") as log:
        subprocess.Popen([sys.executable, str(Path(__file__).with_name("kddt_devtools.py")), "update-env", "_worker", "--job-file", job["job_file"]], stdout=log, stderr=log)


def cmd_update_env(args: argparse.Namespace) -> None:
    action = args.env_action
    if args.backup and (action != "rollback" or args.job_id or args.job_file):
        fail("--backup selects a rollback by itself")
    if action == "start":
        job = create_job(args)
        if args.foreground:
            worker_run(Path(job["job_file"]))
            job = load_job(Path(job["job_file"]))
            if job["status"] == "canceled":
                fail("download canceled; check status before resuming")
        else:
            spawn_worker(job)
        print(json.dumps({"ok": True, "job_id": job["job_id"], "job_file": job["job_file"], "status": job["status"]}, ensure_ascii=False, indent=2))
        return
    if action == "_worker":
        worker_run(Path(args.job_file))
        return
    cosmic_home = resolve_cosmic_home(args, Path(args.project).expanduser().resolve() if args.project else None)
    if action == "rollback" and args.backup:
        backup = Path(args.backup).expanduser().resolve()
        if cosmic_home / ".kddt-backups" not in backup.parents:
            fail("backup is outside the selected COSMIC_HOME")
        rollback_backup(backup)
        return
    if args.job_file and args.job_id:
        fail("choose only one of --job-file and --job-id")
    if args.job_file:
        jf = Path(args.job_file)
    elif args.job_id:
        jf = job_path(cosmic_home, args.job_id)
    else:
        jf = latest_job_file(cosmic_home, unique=action != "status")
    jf = jf.expanduser().resolve()
    job = checked_job(jf, cosmic_home)
    if action == "status":
        print(json.dumps(public_status(job), ensure_ascii=False, indent=2))
    elif action == "resume":
        job = prepare_resume(jf)
        if args.foreground:
            worker_run(jf)
            if load_job(jf)["status"] == "canceled":
                fail("download canceled; check status before resuming")
        else:
            spawn_worker(job)
        print(json.dumps({"ok": True, "job_id": job["job_id"], "job_file": str(jf),
                          "status": load_job(jf)["status"]}, ensure_ascii=False, indent=2))
    elif action == "cancel":
        with file_lock(jf.with_name(".state.lock"), wait=True):
            job = checked_job(jf, cosmic_home)
            if job.get("status") not in {"pending", "running"}:
                fail("only pending or running downloads can be canceled")
            job["cancel_requested"] = True
            save_job(job)
        print(json.dumps({"ok": True, "job_id": job["job_id"], "status": "cancel_requested"}, ensure_ascii=False, indent=2))
    elif action == "apply":
        apply_job(jf)
    elif action == "rollback":
        backup = job.get("backup_dir")
        if not backup:
            fail("no backup_dir on job; pass --backup")
        backup_dir = Path(backup).expanduser().resolve()
        if cosmic_home / ".kddt-backups" not in backup_dir.parents:
            fail("backup is outside the selected COSMIC_HOME")
        rollback_backup(backup_dir)
    else:
        fail(f"unknown update-env action: {action}")
