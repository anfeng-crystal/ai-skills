#!/usr/bin/env python3
"""
Run bounded read-only queries against a selected Cosmic database.

Validate supplied entity ids against metadata. Resolve the business database
from an explicit argument or the environment's local mapping.
"""

from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
import csv
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


APP_NAME = "kingdee_readonly_query"
DEFAULT_TIMEOUT_MS = 30000
DEFAULT_LIMIT = 200


class UsageError(Exception):
    """Raised for user-correctable input problems."""


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate Kingdee metadata, resolve a business DB, then run a read-only SQL query.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Examples:
  python kingdee-readonly-query.py --config ok-cosmic.dev.json --entity FORM --metadata-only
  python kingdee-readonly-query.py --config ok-cosmic.dev.json --entity FORM --business-db DATABASE --sql-file query.sql

Notes:
  - SQL must be a single SELECT/WITH/EXPLAIN statement.
  - If no mapping resolves the business DB, pass --business-db explicitly.
  - A missing PostgreSQL driver is prepared on first use in the user cache.
""",
    )
    parser.add_argument("--env", choices=("dev", "prod"), help="Project environment. Default: dev or the explicitly named config.")
    parser.add_argument("--config", help="Project configuration path. An explicit ok-cosmic.prod.json selects production.")
    parser.add_argument("--mapping", help="Project mapping JSON. Default: config/kingdee-readonly-mappings.<env>.json beside the selected project config.")
    parser.add_argument("--env-file", action="append", default=[], help="Additional .env file to load.")
    parser.add_argument("--entity", action="append", default=[], help="Kingdee entity number to validate and resolve.")
    parser.add_argument("--business-db", help="Business database to query. Overrides mapping resolution.")
    parser.add_argument("--table", action="append", default=[], help="Business table/view to verify exists, e.g. public.tk_xxx.")
    parser.add_argument("--sql", help="Read-only SQL text.")
    parser.add_argument("--sql-file", help="Read-only SQL file.")
    parser.add_argument("--params", help="JSON array or object of SQL parameters.")
    parser.add_argument("--metadata-only", action="store_true", help="Only validate metadata and show mapping resolution.")
    parser.add_argument("--format", choices=["tsv", "json"], default="tsv", help="Output format for query rows.")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help="Maximum rows printed. Default: 200.")
    parser.add_argument("--timeout-ms", type=int, default=DEFAULT_TIMEOUT_MS, help="PostgreSQL statement timeout.")
    parser.add_argument("--verbose", action="store_true", help="Print resolved config and mapping details.")
    return parser.parse_args(argv)


def load_json(path: Path) -> Dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise UsageError(f"File not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise UsageError(f"Invalid JSON file: {path}: {exc}") from exc


def read_password(name: str, paths: Iterable[Path]) -> Optional[str]:
    # Keep project .env settings out of the driver installer's environment.
    if name in os.environ:
        return os.environ[name]
    for path in paths:
        if not path.exists():
            continue
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            if key.strip() == name:
                return value.strip().strip("\"").strip("'")
    return None


def metadata_db_config(config: Dict[str, Any], env_files: Iterable[Path] = ()) -> Dict[str, Any]:
    metadata = config.get("metadataAnalyzer") or {}
    if metadata.get("enabled") is False:
        raise UsageError("metadataAnalyzer.enabled is false; refusing to connect.")
    database = metadata.get("database") or {}
    required = ["host", "port", "dbname", "user"]
    missing = [key for key in required if not database.get(key)]
    if missing:
        raise UsageError(f"Missing metadata database config keys: {', '.join(missing)}")
    password_env = str(database.get("passwordEnv") or "").strip()
    password = read_password(password_env, env_files) if password_env else None
    if password is None:
        password = database.get("password")
    if not password:
        checked = password_env or "metadataAnalyzer.database.password"
        raise UsageError(f"Missing database password; checked {checked}.")
    return {
        "host": database["host"],
        "port": int(database["port"]),
        "dbname": database["dbname"],
        "user": database["user"],
        "password": password,
        "connect_timeout": int(database.get("connectTimeoutSeconds") or 10),
    }


def psycopg2_module():
    from kingdee_db_drivers import load_driver

    try:
        return load_driver("psycopg2")
    except RuntimeError as exc:
        raise UsageError(str(exc)) from None


@contextmanager
def connect_readonly(base: Dict[str, Any], dbname: str, timeout_ms: int):
    psycopg2 = psycopg2_module()
    options = f"-c default_transaction_read_only=on -c statement_timeout={int(timeout_ms)}"
    try:
        connection = psycopg2.connect(
            host=base["host"], port=base["port"], dbname=dbname, user=base["user"],
            password=base["password"], connect_timeout=base["connect_timeout"],
            application_name=APP_NAME, options=options,
        )
        with closing(connection):
            connection.set_session(readonly=True, autocommit=False)
            with connection:
                yield connection
    except psycopg2.Error as exc:
        code = exc.pgcode or ""
        detail = f" (SQLSTATE {code})" if re.fullmatch(r"[0-9A-Z]{5}", code) else ""
        raise UsageError(f"Read-only database operation failed{detail}. Check the selected environment, query and permissions.") from None


def validate_entities(base: Dict[str, Any], entities: Sequence[str], timeout_ms: int) -> List[Dict[str, Any]]:
    if not entities:
        return []
    with connect_readonly(base, base["dbname"], timeout_ms) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                select fnumber, fid, fmodeltype, fparentid, fmasterid, fenabled
                from public.t_meta_entitydesign
                where fnumber = any(%s)
                order by fnumber
                """,
                (list(entities),),
            )
            rows = cur.fetchall()
    found = {row[0] for row in rows}
    missing = [entity for entity in entities if entity not in found]
    if missing:
        raise UsageError(f"Entity not found in metadata DB: {', '.join(missing)}")
    return [
        {
            "number": row[0],
            "fid": row[1],
            "modelType": row[2],
            "parentId": row[3],
            "masterId": row[4],
            "enabled": row[5],
        }
        for row in rows
    ]


def resolve_mapping(mapping_path: Optional[Path], entities: Sequence[str]) -> Tuple[Optional[str], Dict[str, Any]]:
    if not entities or mapping_path is None or not mapping_path.exists():
        return None, {}
    mapping = load_json(mapping_path)
    entity_map = mapping.get("entities") or {}
    resolved: Dict[str, Any] = {}
    dbs = set()
    for entity in entities:
        item = entity_map.get(entity)
        if not item:
            continue
        resolved[entity] = item
        if item.get("businessDb"):
            dbs.add(item["businessDb"])
    if len(dbs) > 1:
        details = ", ".join(f"{entity}:{item.get('businessDb')}" for entity, item in resolved.items())
        raise UsageError(f"Entities resolve to multiple business DBs; pass --business-db explicitly. {details}")
    complete = all((resolved.get(entity) or {}).get("businessDb") for entity in entities)
    return (next(iter(dbs)) if complete and dbs else None), resolved


def parse_table_name(raw: str) -> Tuple[str, str]:
    parts = raw.split(".")
    if len(parts) == 1:
        return "public", parts[0]
    if len(parts) == 2 and all(parts):
        return parts[0], parts[1]
    raise UsageError(f"Invalid table name: {raw}. Use table or schema.table.")


def verify_tables(base: Dict[str, Any], business_db: str, tables: Sequence[str], timeout_ms: int) -> List[str]:
    if not tables:
        return []
    normalized = [parse_table_name(table) for table in tables]
    with connect_readonly(base, business_db, timeout_ms) as conn:
        with conn.cursor() as cur:
            missing = []
            for schema, table in normalized:
                cur.execute(
                    """
                    select 1
                    from information_schema.tables
                    where table_schema = %s and table_name = %s
                    limit 1
                    """,
                    (schema, table),
                )
                if cur.fetchone() is None:
                    missing.append(f"{schema}.{table}")
    if missing:
        raise UsageError(f"Table/view not found in {business_db}: {', '.join(missing)}")
    return [f"{schema}.{table}" for schema, table in normalized]


def read_sql(args: argparse.Namespace) -> Optional[str]:
    if args.sql and args.sql_file:
        raise UsageError("Use either --sql or --sql-file, not both.")
    if args.sql_file:
        return Path(args.sql_file).read_text(encoding="utf-8")
    return args.sql


# Match quoted tokens before comments. Erasing a comment marker inside a value
# would change the query itself, even when the database enforces read-only mode.
SQL_PART = re.compile(
    r"""
      (?<![\w$])[eE]'(?:\\.|''|[^'\\])*'
    | '(?:''|[^'])*' | "(?:""|[^"])*"
    | (?<![\w$])(?P<tag>\$(?:[a-zA-Z_]\w*)?\$).*?(?P=tag)
    | (?P<comment>--[^\n\r]*|/\*.*?\*/)
    | (?P<unfinished>['"]|/\*|(?<![\w$])(?:[eE]'|\$(?:[a-zA-Z_]\w*)?\$))
    """,
    re.DOTALL | re.VERBOSE,
)


def query_parts(sql: str) -> Tuple[str, str]:
    cleaned, masked = [], []
    pos = 0
    for part in SQL_PART.finditer(sql):
        if part["unfinished"] or (part[0].startswith("/*") and "/*" in part[0][2:]):
            raise UsageError("Unclosed quote or unsupported block comment in SQL.")
        text = sql[pos:part.start()]
        cleaned.extend((text, " " if part["comment"] else part[0]))
        masked.extend((text, " " if part["comment"] else "?"))
        pos = part.end()
    return ("".join(cleaned) + sql[pos:]).strip(), ("".join(masked) + sql[pos:]).strip()


def validate_readonly_sql(sql: str) -> str:
    cleaned, masked = query_parts(sql)
    if masked.endswith(";"):
        cleaned = cleaned[:-1].rstrip()
        masked = masked[:-1].rstrip()
    if not cleaned:
        raise UsageError("SQL is empty.")
    if ";" in masked:
        raise UsageError("Only one SQL statement is allowed.")
    if not re.match(r"(?is)^\s*(select|with|explain)\b", masked):
        raise UsageError("Only SELECT/WITH/EXPLAIN statements are allowed.")
    forbidden = re.compile(
        r"(?is)\b(insert|update|delete|merge|upsert|create|alter|drop|truncate|grant|revoke|"
        r"copy|call|do|vacuum|analyze|reindex|cluster|comment|set|reset|listen|notify)\b"
    )
    match = forbidden.search(masked)
    if match:
        raise UsageError(f"Forbidden SQL keyword in read-only query: {match.group(1).upper()}")
    return cleaned


def parse_params(raw: Optional[str]) -> Any:
    if raw is None:
        return None
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise UsageError(f"Invalid --params JSON: {exc}") from exc
    if not isinstance(value, (list, dict)):
        raise UsageError("--params must be a JSON array or object.")
    return value


def run_query(
    base: Dict[str, Any],
    business_db: str,
    sql: str,
    params: Any,
    timeout_ms: int,
    limit: int,
) -> Tuple[List[str], List[Sequence[Any]], bool]:
    with connect_readonly(base, business_db, timeout_ms) as conn:
        with conn.cursor() as cur:
            cur.execute("set transaction read only")
            cur.execute(sql, params)
            columns = [desc[0] for desc in cur.description] if cur.description else []
            rows = cur.fetchmany(max(0, limit) + 1) if columns else []
            truncated = len(rows) > limit
            if truncated:
                rows = rows[:limit]
        conn.rollback()
    return columns, rows, truncated


def print_context(
    config_path: Path,
    metadata_db: str,
    business_db: Optional[str],
    entities: Sequence[Dict[str, Any]],
    resolved_mapping: Dict[str, Any],
    verified_tables: Sequence[str],
    *,
    stream=None,
) -> None:
    print(f"config={config_path}", file=stream)
    print(f"metadata_db={metadata_db}", file=stream)
    print(f"business_db={business_db or '<unresolved>'}", file=stream)
    if entities:
        print("entities=" + json.dumps(entities, ensure_ascii=False), file=stream)
    if resolved_mapping:
        print("mapping=" + json.dumps(resolved_mapping, ensure_ascii=False), file=stream)
    if verified_tables:
        print("verified_tables=" + ",".join(verified_tables), file=stream)


def print_rows(columns: Sequence[str], rows: Sequence[Sequence[Any]], output_format: str, truncated: bool) -> None:
    if output_format == "json":
        print(json.dumps([dict(zip(columns, row)) for row in rows], ensure_ascii=False, default=str, indent=2))
    else:
        writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
        writer.writerow(columns)
        for row in rows:
            writer.writerow(["" if value is None else value for value in row])
    if truncated:
        print("# output truncated by --limit", file=sys.stderr)


def project_config(args):
    configured_root = os.environ.get("KINGDEE_PROJECT_ROOT")
    root = Path(configured_root).expanduser().resolve() if configured_root else None
    if root is None:
        cwd = Path.cwd()
        root = next((p for p in (cwd, *cwd.parents)
                     if any((p / f"ok-cosmic.{e}.json").is_file() for e in ("dev", "prod"))), None)
    if args.config:
        config = Path(args.config).expanduser().absolute()
    else:
        root = root or Path.cwd()
        config = root / f"ok-cosmic.{args.env or 'dev'}.json"

    resolved = config.resolve()
    environments = {name[1] for p in (config, resolved)
                    if (name := re.fullmatch(r"ok-cosmic\.(dev|prod)\.json", p.name))}
    if args.env:
        environments.add(args.env)
    if len(environments) != 1:
        raise UsageError("Environment is missing or conflicts with the configuration. Use --env and the matching project config.")
    label = environments.pop()
    root = root or config.parent
    canonical = root / f"ok-cosmic.{label}.json"
    if not canonical.is_file():
        raise UsageError(f"Project environment configuration not found: {canonical.name}")
    target = load_json(canonical)
    if resolved != canonical.resolve():
        candidate = load_json(resolved)
        def identity(settings):
            db = settings.get("metadataAnalyzer", {}).get("database", {})
            return str(db.get("host") or "").rstrip(".").lower(), str(db.get("port")), db.get("dbname")
        if identity(candidate) != identity(target):
            raise UsageError("The selected database does not match this project's environment configuration.")
        target = candidate
    other = root / f"ok-cosmic.{'dev' if label == 'prod' else 'prod'}.json"
    if other.is_file():
        target_db = target.get("metadataAnalyzer", {}).get("database", {})
        other_db = load_json(other).get("metadataAnalyzer", {}).get("database", {})
        a = str(target_db.get("host") or "").rstrip(".").lower()
        b = str(other_db.get("host") or "").rstrip(".").lower()
        if not a or not b or a == b:
            raise UsageError("DEV and production database targets are not isolated in the project configuration.")
    return resolved, label, root, target


def main(argv: Sequence[str]) -> int:
    args = parse_args(argv)
    config_path, environment, project, config = project_config(args)
    if args.limit < 1 or args.timeout_ms < 1:
        raise UsageError("--limit and --timeout-ms must be positive.")
    mapping_path = None
    if args.mapping:
        mapping_path = Path(args.mapping).expanduser().resolve()
        if not mapping_path.is_file():
            raise UsageError(f"Mapping file not found: {mapping_path}")
        mapping_env = re.fullmatch(r"kingdee-readonly-mappings\.([\w-]+)\.json", mapping_path.name)
        if mapping_env and mapping_env[1] != environment:
            raise UsageError("Mapping and database configuration name different environments.")
    else:
        mapping_path = project / "config" / f"kingdee-readonly-mappings.{environment}.json"
    env_files = [config_path.with_name(".env"), project / ".env"]
    env_files.extend(Path(path).expanduser().resolve() for path in args.env_file)

    if not args.metadata_only:
        sql = read_sql(args)
        if not sql:
            raise UsageError("Missing --sql or --sql-file. Use --metadata-only for metadata checks.")
        readonly_sql = validate_readonly_sql(sql)
        params = parse_params(args.params)
    base = metadata_db_config(config, dict.fromkeys(env_files))
    entities = validate_entities(base, args.entity, args.timeout_ms)
    if args.business_db:
        business_db, resolved_mapping = args.business_db, {}
    else:
        business_db, resolved_mapping = resolve_mapping(mapping_path, args.entity)

    mapped_tables = []
    for item in resolved_mapping.values():
        mapped_tables.extend(item.get("tables") or [])
    requested_tables = list(dict.fromkeys([*mapped_tables, *args.table]))

    if args.metadata_only:
        print_context(config_path, base["dbname"], business_db, entities, resolved_mapping, [])
        return 0

    if not business_db:
        raise UsageError(
            "Business DB is unresolved. Supply a verified environment mapping with --mapping "
            "or pass --business-db explicitly."
        )

    verified = verify_tables(base, business_db, requested_tables, args.timeout_ms)

    if args.verbose:
        print_context(config_path, base["dbname"], business_db, entities, resolved_mapping, verified,
                      stream=sys.stderr if args.format == "json" else sys.stdout)

    columns, rows, truncated = run_query(base, business_db, readonly_sql, params, args.timeout_ms, args.limit)
    if columns:
        print_rows(columns, rows, args.format, truncated)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except UsageError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2)
