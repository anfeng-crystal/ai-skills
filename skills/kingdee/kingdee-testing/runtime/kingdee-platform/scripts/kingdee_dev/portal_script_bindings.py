"""Independently read script relations, XML designs and runtime metadata."""
from hashlib import sha256
import json
from xml.etree import ElementTree


METADATA_SOURCES = (
    ("form-design", "t_meta_formdesign", "0::bigint", "''::text"),
    ("entity-design", "t_meta_entitydesign", "0::bigint", "''::text"),
    ("form-runtime", "t_meta_form", "ftype", "fkey"),
    ("entity-runtime", "t_meta_entity", "ftype", "fkey"),
)
BINDING_KEYS = {"classname", "scriptid", "pluginscriptid", "scriptnumber", "scriptcode"}
MAX_REFERENCES = 1000
MAX_DOCUMENT_BYTES = 4 * 1024 * 1024


def classify_bindings(content, row):
    """Return recognized binding fields and whether matching metadata was ambiguous."""
    path = row["class_name"]
    bare_path = path.removesuffix(".ts")
    number, identifier = row["number"], row["id"]
    bindings = set()
    uncertain = False

    def check(key, value):
        nonlocal uncertain
        key = key.rsplit("}", 1)[-1].lower()
        val = value.strip()
        if val in {path, bare_path}:
            if key in BINDING_KEYS:
                bindings.add(key)
            else:
                uncertain = True
            return
        if (key in {"scriptid", "pluginscriptid"} and val == identifier
                or key in {"scriptnumber", "scriptcode"} and val == number):
            bindings.add(key)
            return
        if (path.casefold() in val.casefold()
                or key == "classname" and val.casefold() in {number.casefold(), number.casefold() + ".ts"}
                or key in BINDING_KEYS and val.casefold() in {number.casefold(), identifier.casefold()}):
            uncertain = True

    def inspect(value, key=""):
        if isinstance(value, dict):
            for name, val in value.items():
                inspect(val, name)
        elif isinstance(value, list):
            for val in value:
                inspect(val, key)
        elif isinstance(value, str):
            data = value.lstrip()
            if data and data[0] in "{[" and any(ref in data for ref in (number, identifier)):
                try:
                    inspect(json.loads(data))
                except (ValueError, RecursionError):
                    check(key, value)
            else:
                check(key, value)

    try:
        if not isinstance(content, str):
            return [], True
        if content.lstrip().startswith("<"):
            for node in ElementTree.fromstring(content).iter():
                if node.text:
                    inspect(node.text, node.tag)
                for key, value in node.attrib.items():
                    check(key, value)
        else:
            inspect(json.loads(content))
    except (ValueError, ElementTree.ParseError, RecursionError):
        return [], True
    return sorted(bindings), uncertain


def read_script_bindings(query, row, pages, *, target_app=None):
    path = row["class_name"]
    scope = "target-app" if target_app else "environment"
    if not isinstance(path, str) or not path or not row["number"] or not row["id"]:
        return make_evidence(pages, [], ["script-identity"], scope=scope)
    forms = set()
    if target_app:
        query.execute("""
            SELECT fnumber FROM public.t_meta_formdesign WHERE fbizappid=%s
            UNION SELECT fnumber FROM public.t_meta_entitydesign WHERE fbizappid=%s
            ORDER BY 1 LIMIT 2001
        """, (target_app, target_app))
        forms = {doc["fnumber"] for doc in query.fetchall()}
        if len(forms) > 2000:
            return make_evidence(pages, [], ["application-resource-limit"], scope=scope)
        forms = sorted({form + suffix for form in forms for suffix in ("", "_mob", "_list", "_moblist")})
    # The number remains literal even if the native serializer escapes slashes in the
    # class path. Check the internal ID too for references that omit the path.
    needles = row["number"], row["id"]
    found, unknown = [], []
    for source, table, type_field, key_field in METADATA_SOURCES:
        owners = ""
        owner_args = ()
        if target_app:
            if source.endswith("-design"):
                owners, owner_args = " AND fbizappid=%s", (target_app,)
            else:
                owners, owner_args = " AND fnumber=ANY(%s)", (forms,)
        query.execute(f"""
            SELECT fid AS id, fnumber AS form, {type_field} AS type, {key_field} AS key,
                   CASE WHEN octet_length(fdata)<=%s THEN fdata END AS payload
            FROM public.{table}
            WHERE (strpos(fdata,%s)>0 OR strpos(fdata,%s)>0){owners}
            ORDER BY fnumber, 3, 4, fid LIMIT %s
        """, (MAX_DOCUMENT_BYTES, *needles, *owner_args, MAX_REFERENCES + 1))
        rows = query.fetchall()
        if len(rows) > MAX_REFERENCES:
            unknown.append(f"{source}:limit")
        for rec in rows[:MAX_REFERENCES]:
            fields, uncertain = classify_bindings(rec["payload"], row)
            identity = {"source": source, **{k: rec[k] for k in ("id", "form", "type", "key")}}
            if fields:
                found.append({**identity, "fields": fields,
                              "sha256": sha256(rec["payload"].encode()).hexdigest()})
            if uncertain:
                unknown.append(identity)
    return make_evidence(pages, found, unknown, scope=scope)


def make_evidence(pages, references, unknown, *, scope):
    status = "unknown" if unknown else "bound" if pages or references else "unbound"
    content = {"status": status, "scope": scope, "metadata": references, "unresolved": unknown}
    fingerprint = sha256(json.dumps({"relationships": pages, **content},
                                    sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return {**content, "sha256": fingerprint}
