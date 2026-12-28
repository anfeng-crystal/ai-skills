"""Project configuration and metadata parsing for read-only database routing."""

import json
import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


class ConfigError(RuntimeError):
    """Raised when metadata analyzer configuration cannot support the requested action."""


def load_json(path: Path) -> Dict[str, Any]:
    """Read a JSON object from disk and raise a concise configuration error."""
    try:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError as exc:
        raise ConfigError(f"找不到配置文件: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ConfigError(f"配置文件不是有效 JSON: {path}:{exc.lineno}:{exc.colno} {exc.msg}") from exc

    if not isinstance(data, dict):
        raise ConfigError(f"配置文件必须是 JSON 对象: {path}")
    return data


def resolve_path(base_dir: Path, raw_path: str) -> Path:
    """Resolve absolute or project-relative paths."""
    expanded = Path(os.path.expanduser(raw_path))
    if expanded.is_absolute():
        return expanded.resolve()
    return (base_dir / expanded).resolve()


def safe_path_segment(value: str, fallback: str) -> str:
    """Create a short filesystem-safe path segment."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", value.strip()).strip("._-")
    return cleaned[:80] if cleaned else fallback


def config_environment_label(config_path: Path) -> str:
    """Infer a stable environment/cache label from the ok-cosmic config name."""
    stem = config_path.stem
    if stem.startswith("ok-cosmic."):
        return safe_path_segment(stem.split(".", 1)[1], "default")
    if stem == "ok-cosmic":
        return "default"
    return safe_path_segment(stem, "default")


def project_root(config: Dict[str, Any], config_path: Path) -> Path:
    """Resolve the project root used for relative analyzer paths."""
    project = config.get("project") if isinstance(config.get("project"), dict) else {}
    raw_root = str(project.get("root", "")).strip()
    return resolve_path(config_path.parent, raw_root) if raw_root else config_path.parent.resolve()


def analyzer_config(config: Dict[str, Any]) -> Dict[str, Any]:
    """Return the metadataAnalyzer object or an empty object."""
    value = config.get("metadataAnalyzer")
    return value if isinstance(value, dict) else {}


def as_string_list(value: Any) -> List[str]:
    """Normalize a scalar or array config value to a list of non-blank strings."""
    if isinstance(value, str):
        values = [value]
    elif isinstance(value, list):
        values = [str(item) for item in value]
    else:
        values = []
    return [item.strip() for item in values if item and item.strip()]


def dotenv_paths(config: Dict[str, Any], config_path: Path) -> List[Path]:
    """Return configured and conventional dotenv files used for DB credentials."""
    root_dir = project_root(config, config_path)
    metadata = analyzer_config(config)
    database = metadata.get("database") if isinstance(metadata.get("database"), dict) else {}
    candidates: List[Path] = []

    for raw_path in as_string_list(metadata.get("envFiles")) + as_string_list(database.get("envFiles")):
        candidates.append(resolve_path(root_dir, raw_path))

    candidates.extend([
        config_path.with_suffix(".env"),
        config_path.parent / ".env",
        root_dir / ".env",
    ])

    seen = set()
    ordered: List[Path] = []
    for path in candidates:
        resolved = path.expanduser().resolve()
        if resolved not in seen:
            seen.add(resolved)
            ordered.append(resolved)
    return ordered


def read_dotenv(path: Path) -> Dict[str, str]:
    """Read a small dotenv file without mutating the process environment."""
    values: Dict[str, str] = {}
    if not path.is_file():
        return values

    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return values

    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key or any(char.isspace() for char in key):
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        values[key] = value
    return values


def dotenv_values(config: Dict[str, Any], config_path: Path) -> Dict[str, str]:
    """Merge dotenv values in lookup order; earlier files win."""
    merged: Dict[str, str] = {}
    for path in dotenv_paths(config, config_path):
        for key, value in read_dotenv(path).items():
            merged.setdefault(key, value)
    return merged


def resolve_database_password(config: Dict[str, Any], config_path: Path) -> Tuple[Optional[str], str]:
    """
    Resolve metadata DB password from environment, dotenv, or legacy JSON.

    The returned source label is safe to print because it never contains the
    password value.
    """
    metadata = analyzer_config(config)
    database = metadata.get("database") if isinstance(metadata.get("database"), dict) else {}
    password_env = str(database.get("passwordEnv", "")).strip()

    if password_env:
        process_value = os.getenv(password_env)
        if process_value:
            return process_value, f"env:{password_env}"
        dot_values = dotenv_values(config, config_path)
        dot_value = dot_values.get(password_env)
        if dot_value:
            return dot_value, f"dotenv:{password_env}"

    json_password = str(database.get("password", "")).strip()
    if json_password:
        return json_password, "json:metadataAnalyzer.database.password"

    checked = ["process env", "dotenv files", "metadataAnalyzer.database.password"]
    if password_env:
        checked.insert(0, f"passwordEnv:{password_env}")
    return None, ", ".join(checked)


def parse_fdata(fdata_raw: Any) -> Tuple[str, Optional[ET.Element]]:
    """Parse Cosmic metadata fdata and return its format marker plus XML root."""
    if not fdata_raw:
        return "empty", None
    text = fdata_raw.strip() if isinstance(fdata_raw, str) else str(fdata_raw)
    if text.startswith("<"):
        try:
            return "xml", ET.fromstring(text)
        except ET.ParseError:
            return "error", None
    return "unknown", None
