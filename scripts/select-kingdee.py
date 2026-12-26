"""Select the installed Kingdee provider in Codex without removing any skills."""
import argparse
import json
import os
from pathlib import Path
import re
import tempfile
import tomllib

PLUGIN = "kingdee-dev@kingdee-dev-local"
MARKET = "kingdee-dev-local"
BEGIN = "# BEGIN ai-skills Kingdee provider"
END = "# END ai-skills Kingdee provider"
SETTING = re.compile(r'(?m)(^\[plugins\."kingdee-dev@kingdee-dev-local"\][ \t]*\n(?:[ \t]*(?:#.*)?\n)*[ \t]*enabled[ \t]*=[ \t]*)(true|false)\b')


def select(home, source, mode, apply=False):
    codex = home / ".codex"
    config = codex / "config.toml"
    if config.is_symlink():
        raise ValueError("Refusing to replace a linked config.toml")
    original = config.read_bytes()
    text = original.decode().replace("\r\n", "\n")
    data = tomllib.loads(text)
    installed = data.get("plugins", {}).get(PLUGIN, {}).get("enabled")
    entries = sorted(source.glob("kingdee-*/SKILL.md"))
    if not entries:
        raise ValueError("No Kingdee skill sources found")
    paths = {str(p.resolve()) for p in entries}
    links = [home / d / "skills" / p.parent.name for p in entries for d in (".codex", ".agents")]
    missing = sum(not link.exists() for link in links)
    conflicts = [link for link in links if (link.exists() or link.is_symlink())
                 and (not link.is_symlink() or link.resolve() != (source / link.name).resolve())]
    exclusions = [c for c in data.get("skills", {}).get("config", []) if not c.get("enabled", True)]
    disabled = {c.get("path") for c in exclusions} & paths
    enabled = len(paths - disabled)
    if mode == "status":
        return dict(plugin=installed, localAllowed=enabled, localTotal=len(entries),
                    missingLinks=missing, conflictingLinks=len(conflicts))
    if conflicts or missing:
        raise ValueError("Check local links in .codex/skills and .agents/skills before switching")
    if not isinstance(installed, bool) or len(SETTING.findall(text)) != 1:
        raise ValueError("Install the Codex plugin first or check its enabled setting")
    if mode == "plugin":
        root = Path(data["marketplaces"][MARKET]["source"])
        receipt = json.loads((root / "package-selection.json").read_text())
        cache = codex / "plugins/cache" / MARKET / "kingdee-dev" / receipt["version"] / "skills"
        required = {p.parent.name for p in entries} - {"kingdee-metadata-change", "kingdee-metadata-analyzer"}
        required.add("kingdee-metadata")
        if (receipt["profile"] != "full" or set(receipt["included"]) != required
                or not all((cache / name / "SKILL.md").is_file() for name in required)):
            raise ValueError("Install the matching full plugin before disabling local skills")
    block = BEGIN + "\n" + "".join(
        "[[skills.config]]\npath = " + json.dumps(p, ensure_ascii=False) + "\nenabled = false\n"
        for p in sorted(paths)) + END + "\n"
    if BEGIN in text or END in text:
        if text.count(BEGIN) != 1 or text.count(END) != 1 or block not in text:
            raise ValueError("Managed section has changed. Inspect it before switching")
        text = text.replace(block, "")
    remaining = tomllib.loads(text).get("skills", {}).get("config", [])
    names = {p.parent.name for p in entries}
    if any(c.get("name") in names or c.get("path") in paths for c in remaining):
        raise ValueError("An existing Skill override conflicts with this selection")
    updated = SETTING.sub(lambda m: m[1] + str(mode == "plugin").lower(), text)
    if mode == "plugin":
        updated = updated.rstrip("\n") + "\n" + block
    assert tomllib.loads(updated)["plugins"][PLUGIN]["enabled"] == (mode == "plugin")
    payload = (updated.replace("\n", "\r\n") if b"\r\n" in original else updated).encode()
    if apply and original != payload:
        with tempfile.NamedTemporaryFile(dir=codex, delete=False) as out:
            temp = Path(out.name)
            out.write(payload)
        try:
            if config.is_symlink() or config.read_bytes() != original:
                raise ValueError("Config changed during selection")
            os.replace(temp, config)
        finally:
            temp.unlink(missing_ok=True)
    return dict(mode=mode, changed=apply and original != payload,
                wouldChange=original != payload, localEnabled=len(paths) if mode == "local" else 0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("status", "plugin", "local"))
    parser.add_argument("--apply", action="store_true", help="write the selection (preview by default)")
    args = parser.parse_args()
    try:
        print(json.dumps(select(Path.home(), Path(__file__).resolve().parents[1] / "skills/kingdee",
                                args.mode, args.apply), ensure_ascii=False))
    except (KeyError, OSError, ValueError) as error:
        parser.error(str(error))
