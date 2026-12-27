"""Shared local page identity contract; never infer identity from navigation."""

from __future__ import annotations

from typing import Any


PAGE_TYPES = {"list", "detail", "edit", "dialog"}
IDENTITY_FIELDS = ("formId", "pageType", "pageElement")
EVIDENCE_FIELDS = ("route", *IDENTITY_FIELDS)


def nonempty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def expected_page(value: Any) -> dict[str, str]:
    """Validate an explicitly declared expectation, without manufacturing IDs."""
    if not isinstance(value, dict) or set(value) != set(IDENTITY_FIELDS):
        raise ValueError("page requires only formId, pageType and pageElement")
    if any(not nonempty_string(value[field]) for field in IDENTITY_FIELDS):
        raise ValueError("page identity fields must be non-empty strings")
    normalized = {field: value[field].strip() for field in IDENTITY_FIELDS}
    if normalized["pageType"] not in PAGE_TYPES:
        raise ValueError("pageType must be list, detail, edit or dialog")
    return normalized


def check_page(step: dict[str, Any], observed: Any) -> dict[str, Any]:
    """Compare before redaction. A match proves only supplied identity agreement."""
    if "page" not in step:
        return {"status": "not-requested"}
    expected = expected_page(step["page"])
    actual = observed if isinstance(observed, dict) else {}
    mismatches = [
        field for field in IDENTITY_FIELDS
        if nonempty_string(actual.get(field)) and actual[field].strip() != expected[field]
    ]
    missing = [field for field in EVIDENCE_FIELDS if not nonempty_string(actual.get(field))]
    if mismatches:
        # An explicit wrong identity remains actionable even when other proof is absent.
        return {"status": "wrong_page", "mismatchedFields": mismatches, "missingFields": missing}
    if missing:
        return {"status": "missing", "missingFields": missing}
    return {"status": "matched"}


def recording_index(paths):
    """Inspect only named recordings. A decodable frame count does not establish business success."""
    import json
    import math
    import subprocess

    seen = set()
    for path in paths:
        if path.is_symlink() or not path.is_file() or path.resolve() in seen:
            raise ValueError("录制须为显式指定且不重复的普通文件")
        seen.add(path.resolve())
        probe = subprocess.run(["ffprobe", "-v", "error", "-protocol_whitelist", "file",
                                "-select_streams", "v:0", "-count_frames", "-show_entries",
                                "format=duration:stream=width,height,nb_read_frames", "-of", "json",
                                str(path.resolve())], capture_output=True, text=True, timeout=120)
        entry = {"file": str(path), "status": "invalid"}
        if probe.returncode == 0 and not probe.stderr.strip():
            info = json.loads(probe.stdout)
            try:
                video = info["streams"][0]
                duration = float(info["format"]["duration"])
                frames = int(video["nb_read_frames"])
                if math.isfinite(duration) and duration > 0 and min(frames, video["width"], video["height"]) > 0:
                    entry.update(status="decoded", seconds=duration, frames=frames,
                                 width=video["width"], height=video["height"])
            except (IndexError, KeyError, ValueError, TypeError):
                pass
        yield entry


if __name__ == "__main__":
    import argparse
    import json
    import subprocess
    from pathlib import Path

    parser = argparse.ArgumentParser(description="核对指定录屏并输出 JSON 索引")
    parser.add_argument("--recordings", type=Path, nargs="+", required=True)
    try:
        rows = list(recording_index(parser.parse_args().recordings))
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        parser.error(str(error))
    print(json.dumps(rows, ensure_ascii=False))
    raise SystemExit(int(any(row["status"] != "decoded" for row in rows)))
