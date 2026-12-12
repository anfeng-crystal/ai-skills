import argparse
import json
import re
import sys
from itertools import zip_longest
from pathlib import Path
from urllib.parse import urlsplit


def load_sdk(path=None):
    sdk_path = Path(path).expanduser() if path is not None else Path(__file__).resolve().parent.parent / "assets" / "sdk.json"
    with sdk_path.open('r', encoding='utf-8') as f:
        sdk = json.load(f)
    if not isinstance(sdk, dict) or not isinstance(sdk.get('classes'), list):
        raise ValueError("Expected an SDK class list")
    for cls in sdk['classes']:
        if not isinstance(cls, dict) or not cls.get('name') or not cls.get('full_name'):
            raise ValueError("Invalid class identity")
    return sdk


def source_label(value):
    """Omit credentials and signed query parameters from user-provided index metadata."""
    if not isinstance(value, str):
        return 'unknown'
    try:
        url = urlsplit(value)
        if url.scheme in ('http', 'https') and url.hostname:
            return url._replace(netloc=url.netloc.rsplit('@', 1)[-1], query='', fragment='').geturl()
    except ValueError:
        pass
    return 'unknown'


def version_parts(value):
    """Read stated numeric components without inventing a missing patch version."""
    if not isinstance(value, str):
        return None
    match = re.fullmatch(r"(?:Cosmic\s+)?[vV]?(\d+(?:\.\d+)*)", value.strip(), re.IGNORECASE)
    return tuple(int(part) for part in match.group(1).split('.')) if match else None


def version_comparison(index_version, target_version):
    if target_version is None or (isinstance(target_version, str) and not target_version.strip()):
        return "target-not-specified"
    indexed, target = version_parts(index_version), version_parts(target_version)
    if indexed is None or target is None:
        return "unknown"
    if any(left != right for left, right in zip(indexed, target)):
        return "different-version"
    if len(indexed) < 3 or len(target) < 3 or len(indexed) != len(target):
        return "incomplete-version"
    return "same-version"


def evidence_header(sdk, target_version=None):
    metadata = sdk.get('metadata', {}) if isinstance(sdk, dict) else {}
    if not isinstance(metadata, dict):
        metadata = {}
    index_version = metadata.get('version')
    target_label = target_version if target_version is not None and str(target_version).strip() else "not provided"
    lines = [
        "## SDK evidence",
        f"- Index version: {index_version or 'unknown'}",
        f"- Index source: {source_label(metadata.get('source_url'))}",
        f"- Index crawl time: {metadata.get('crawl_time') or 'unknown'}",
        f"- Requested target version: {target_label}",
        f"- Version comparison: {version_comparison(index_version, target_version)}",
        "- Project compatibility: unverified",
        "- Evidence scope: index-candidate; not confirmed-project.",
        "A matching index version or a unique result does not prove this API is available in the target project. "
        "Verify candidates against the target project's resolved JARs, same-version documentation or compilation against a classpath matching that target. "
        "An incomplete version (for example 7.0) does not identify a patch release; no method introduction version is inferred.",
    ]
    return "\n".join(lines)


def search(sdk, query, limit=10, target_version=None):
    """Search without filtering other versions, while keeping compatibility unverified."""
    return evidence_header(sdk, target_version) + "\n\n" + _search_results(sdk, query, limit)


def format_method(method):
    names, types = method.get('paramNames') or [], method.get('paramTypes') or []
    # Parameter names can be absent in external indexes. Never truncate types to match them.
    params = [f"{ptype or '?'} {name or ''}".strip() for ptype, name in zip_longest(types, names)]
    if method.get('paramTypes') is None and not params:
        params.append('?')
    parts = [method.get('modifiers')]
    if not method.get('constructor'):
        parts.append(method.get('returnType') or '[unknown return type]')
    parts.append(f"{method['name']}({', '.join(params)})")
    if method.get('throwExceptions'):
        parts.append('throws ' + ', '.join(method['throwExceptions']))
    sig = ' '.join(part for part in parts if part)
    lines = [f"### `{method['name']}`", f"**Signature:** `{sig}`"]
    if (len(names) != len(types) or method.get('paramTypes') is None
            or not all(types) or not all(names)
            or (not method.get('constructor') and not method.get('returnType'))):
        lines.append("*Parameter or return metadata is incomplete. Verify the declaration.*")
    flags = [flag for flag in ('scriptDeprecated', 'sdkInternal') if method.get(flag) is True]
    if any(a.get('name') in ('Deprecated', 'java.lang.Deprecated') for a in method.get('annotations') or []):
        flags.append('@Deprecated')
    if flags:
        lines.append("**Index flags:** " + ', '.join(flags))
    if method.get('comment'):
        lines.append(f"**Comment:** {method['comment']}")
    for tag in method.get('tags') or []:
        if tag.get('name') and (tag.get('comment') or tag['name'] == '@deprecated'):
            lines.append(f"- {tag['name']} {tag.get('comment') or ''}".rstrip())
    return lines


def format_class(cls_data, method_name=None):
    lines = [f"# Class: {cls_data['full_name']}", f"**Type:** {cls_data.get('type') or 'unknown'}"]
    if cls_data.get('declare'):
        lines.append(f"**Declaration:** `{cls_data['declare']}`")
    if cls_data.get('is_deprecated') is True:
        lines.append("**Class index flag:** is_deprecated")
    if cls_data.get('comment'):
        lines.append(f"**Description:** {cls_data['comment']}")
    if cls_data.get('interfaces'):
        lines.append(f"**Interfaces:** {', '.join(cls_data['interfaces'])}")

    lines.append("\n## Methods")
    methods = cls_data.get('methods') or []
    if method_name is not None:
        methods = [m for m in methods if m['name'] == method_name]
    if not methods:
        reason = (f"`{method_name}` is not listed" if method_name is not None else "No methods are listed")
        lines.append(
            f"*{reason} in this class's index record. "
            "Inherited method availability is unverified; check the target class hierarchy, visibility and signatures.*"
        )
    for method in methods:
        lines.extend(format_method(method))
        lines.append("")
    return "\n".join(lines)


def exact_classes(classes, name):
    key = name.lower()
    full = [c for c in classes if c['full_name'].lower() == key]
    return full or [c for c in classes if c['name'].lower() == key]


def class_summary(cls):
    # Multi-hit lists should not expand whole Javadoc paragraphs and embedded markup.
    comment = (cls.get('comment') or '').strip()
    return re.split(r'[。\n]|\.\s', comment, maxsplit=1)[0][:120] or 'No description'


def format_matches(matches, limit, method_name=None):
    if len(matches) == 1:
        return format_class(matches[0], method_name)
    if len(matches) > limit:
        lines = [f"Found {len(matches)} matching classes. Please be more specific. Top {limit}:"]
    else:
        lines = [f"Found {len(matches)} classes:"]
    for cls in matches[:limit]:
        lines.append(f"- {cls['full_name']}: {class_summary(cls)}")
    if method_name is not None:
        lines.append(f"Use a fully qualified class name followed by #{method_name} to check its declarations.")
    return "\n".join(lines)


def _search_results(sdk, query, limit=10):
    query = query.strip()
    if not query:
        raise ValueError("Empty query")
    classes = sdk['classes']
    matches = exact_classes(classes, query)
    if matches:
        return format_matches(matches, limit)

    # '#' is explicit. A dotted prefix may also be a package, so split only known owners.
    owner, marker, method = query.partition('#')
    if not marker:
        owner, _, method = query.rpartition('.')
    if owner:
        owners = exact_classes(classes, owner)
        if owners and method:
            return format_matches(owners, limit, method)
    elif method:
        # Java method names are case-sensitive. Do not turn a mention in Javadoc into a declaration.
        owners = [c for c in classes if any(m['name'] == method for m in c.get('methods') or [])]
        if owners:
            return format_matches(owners, limit, method)
    if marker:
        return f"No results found for '{query}'."

    key = query.lower()
    matches = [c for c in classes if key in c['name'].lower() or key in c['full_name'].lower()]
    if matches:
        return format_matches(matches, limit)

    def mentions(cls):
        if key in (cls.get('comment') or '').lower():
            return True
        return any(key in m['name'].lower() or key in (m.get('comment') or '').lower()
                   for m in cls.get('methods') or [])

    matches = [c for c in classes if mentions(c)]
    if not matches:
        return f"No results found for '{key}'."
    if len(matches) > limit:
        lines = [f"Found {len(matches)} classes containing '{key}'. Top {limit}:"]
        for cls in matches[:limit]:
            lines.append(f"- {cls['full_name']} ({class_summary(cls)})")
    else:
        lines = [f"Found '{key}' in {len(matches)} classes:"]
        lines.extend(f"- {cls['full_name']}" for cls in matches)
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("query", help="Class, Class#method, Class.method, #method, or keyword. Quote # and match Java method case.")
    parser.add_argument("--target-version", help="Requested platform version, e.g. 7.0 or 7.0.13; missing patch stays unknown")
    parser.add_argument("--sdk-path", type=Path, help="Path to a user-provided SDK index; defaults to the bundled index")
    args = parser.parse_args()
    if not args.query.strip():
        parser.error("query must not be blank")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    sdk = {}
    try:
        sdk = load_sdk(args.sdk_path)
        print(search(sdk, args.query, target_version=args.target_version))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(evidence_header(sdk, args.target_version))
        reason = "cannot read SDK index" if isinstance(error, OSError) else "invalid SDK index"
        print(f"Error: {reason} ({type(error).__name__}).")
        sys.exit(1)
