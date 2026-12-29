"""Compile a declarative multitable query without accepting SQL input."""
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Query:
    sql: str
    params: tuple


@dataclass(frozen=True)
class Prepared:
    result: Query
    checks: tuple
    dimensions: tuple
    measures: tuple
    limit: int


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]{0,62}", value):
        raise ValueError("表、模式、别名和字段须为有效的单段 SQL 标识")
    return f'"{value}"'


def table(value):
    if not isinstance(value, str) or value.count(".") != 1:
        raise ValueError("物理表须显式指定 schema.table")
    return ".".join(identifier(part) for part in value.split("."))


def fields(value, allowed, required=()):
    if not isinstance(value, dict) or not set(required) <= value.keys() or value.keys() - set(allowed):
        raise ValueError(f"配置字段应来自 {', '.join(allowed)}，必需 {', '.join(required)}")
    return value


def terms(conditions):
    binary = {"eq": "=", "ne": "<>", "ge": ">=", "gt": ">", "le": "<=", "lt": "<"}
    if not isinstance(conditions, list) or len(conditions) > 40:
        raise ValueError("每个数据源最多支持 40 条过滤条件")
    predicates, params = [], []
    for raw in conditions:
        condition = fields(raw, ("field", "op", "value"), ("field", "op"))
        field = identifier(condition["field"])
        op = condition["op"]
        value = condition.get("value")
        if not isinstance(op, str):
            raise ValueError("过滤操作须为字符串")
        if op in ("is_null", "not_null") and "value" not in condition:
            predicates.append(f"{field} IS {'NOT ' if op == 'not_null' else ''}NULL")
        elif op in binary and value is not None and not isinstance(value, (dict, list)):
            predicates.append(f"{field} {binary[op]} %s")
            params.append(value)
        elif op in ("in", "between") and isinstance(value, list) and all(
                item is not None and not isinstance(item, (dict, list)) for item in value):
            if op == "between" and len(value) == 2:
                predicates.append(f"{field} BETWEEN %s AND %s")
            elif op == "in" and 1 <= len(value) <= 1000:
                predicates.append(f"{field} IN ({', '.join(['%s'] * len(value))})")
            elif op == "in" and not value:
                predicates.append("1 = 0")
            else:
                raise ValueError("区间需要两个边界，in 最多 1000 值")
            params.extend(value)
        else:
            raise ValueError("过滤操作或值不受支持，空值请用 is_null/not_null")
    return (f" WHERE {' AND '.join(predicates)}" if predicates else ""), params


def metric(metric_spec, compile_field):
    spec = fields(metric_spec, ("op", "field", "zero"), ("op",))
    op = spec["op"]
    if op not in ("sum", "count", "min", "max"):
        raise ValueError("统计只支持 sum、count、min、max")
    zero = spec.get("zero", False)
    if type(zero) is not bool:
        raise ValueError("zero 应为布尔值")
    if "field" in spec:
        content = compile_field(spec["field"])
    elif op == "count":
        content = "*"
    else:
        raise ValueError("该统计需要指定字段")
    expression = f"{op.upper()}({content})"
    return f"COALESCE({expression}, 0)" if zero else expression


def prepare(contract):
    fields(contract, ("env", "route", "base", "joins", "groupBy", "measures", "limit", "actual"),
           ("env", "route", "base", "groupBy", "measures"))
    if contract["env"] not in ("dev", "prod"):
        raise ValueError("对账契约须明确为 dev 或 prod 环境")
    if contract["route"] is not None and (not isinstance(contract["route"], str) or not contract["route"]):
        raise ValueError("route 应为非空工程业务库路由，或用 null 显式选择元数据库")
    base = fields(contract["base"], ("table", "filters"), ("table", "filters"))
    if not base["filters"]:
        raise ValueError("来源须有显式范围过滤，请按已获准的数据范围配置")
    where, base_params = terms(base["filters"])
    source = f'"base" AS (SELECT * FROM {table(base["table"])}{where})'
    ctes, bindings, checks = [source], [], []
    params = list(base_params)
    available = {"base": None}
    many_keys = set()
    joins = contract.get("joins", [])
    if not isinstance(joins, list) or len(joins) > 8:
        raise ValueError("joins 须为数组，最多 8 项")
    for association in joins:
        join = fields(association, ("alias", "table", "kind", "cardinality", "on", "filters", "aggregate"),
                      ("alias", "table", "kind", "cardinality", "on"))
        alias = join["alias"]
        alias_sql = identifier(alias)
        if alias in available or alias.lower().startswith("_reconcile_"):
            raise ValueError("重复或保留的关联别名")
        if join["kind"] not in ("left", "inner") or join["cardinality"] not in ("one", "many"):
            raise ValueError("关联只支持 left/inner 和 one/many")
        on = join["on"]
        if not isinstance(on, dict) or not on:
            raise ValueError("on 须为来源键到目标键的一一映射")
        base_keys = [identifier(key) for key in on]
        target_keys = [identifier(key) for key in on.values()]
        if len(set(target_keys)) != len(on):
            raise ValueError("关联目标键不能重复")
        match = " AND ".join(f'"base".{left} = {alias_sql}.{right}' for left, right in zip(base_keys, target_keys))
        target_where, target_params = terms(join.get("filters", []))
        related = " AND ".join(f'"base".{left} = source_rows.{right}'
                               for left, right in zip(base_keys, target_keys))
        scoped = f'EXISTS (SELECT 1 FROM "base" WHERE {related})'
        condition = f"{target_where} AND " if target_where else " WHERE "
        target_sql = (f'SELECT source_rows.* FROM {table(join["table"])} AS source_rows'
                      f'{condition}{scoped}')
        identity = f'WITH {source}, {alias_sql} AS ({target_sql})'
        if join["cardinality"] == "one":
            if "aggregate" in join:
                raise ValueError("单值关联无需预聚合")
            key_list = ", ".join(f"{alias_sql}.{key}" for key in target_keys)
            checks.append((alias, Query(f"{identity} SELECT 1 FROM {alias_sql} "
                                        f"GROUP BY {key_list} HAVING COUNT(*) > 1 LIMIT 1",
                                        tuple(base_params + target_params))))
            selected = target_sql
            available[alias] = None
        else:
            aggregates = join.get("aggregate")
            if not isinstance(aggregates, dict) or not aggregates or set(aggregates) & set(on.values()):
                raise ValueError("多值关联须按目标键预聚合，且不能覆盖目标键")
            key_list = ", ".join(target_keys)
            aggregate_sql = ", ".join(f"{metric(value, identifier)} AS {identifier(key)}"
                                      for key, value in aggregates.items())
            selected = f"SELECT {key_list}, {aggregate_sql} FROM ({target_sql}) AS source_rows GROUP BY {key_list}"
            available[alias] = set(on.values()) | set(aggregates)
            # A repeated base key would multiply the already pre-aggregated child amount.
            signature = tuple(sorted(on))
            if signature not in many_keys:
                many_keys.add(signature)
                qualified = [f'"base".{key}' for key in base_keys]
                applicable = " AND ".join(f"{key} IS NOT NULL" for key in qualified)
                group = ", ".join(qualified)
                checks.append((alias, Query(f'WITH {source} SELECT 1 FROM "base" WHERE {applicable} '
                                            f'GROUP BY {group} HAVING COUNT(*) > 1 LIMIT 1',
                                            tuple(base_params))))
        ctes.append(f"{alias_sql} AS ({selected})")
        bindings.append(f'{join["kind"].upper()} JOIN {alias_sql} ON {match}')
        params.extend(target_params)

    def reference(value):
        if not isinstance(value, str) or value.count(".") != 1:
            raise ValueError("字段引用须为 别名.字段")
        alias, key = value.split(".")
        if alias not in available or (available[alias] is not None and key not in available[alias]):
            raise ValueError("字段引用不在关联或预聚合输出中")
        return f"{identifier(alias)}.{identifier(key)}"

    dims, measures = contract["groupBy"], contract["measures"]
    if (not isinstance(dims, dict) or not isinstance(measures, dict) or not measures
            or len(dims) + len(measures) > 50 or set(dims) & set(measures)):
        raise ValueError("groupBy 与 measures 须为不重名的字段映射，最多 50 项")
    values = [f"{reference(value)} AS {identifier(key)}" for key, value in dims.items()]
    values.extend(f"{metric(spec, reference)} AS {identifier(key)}" for key, spec in measures.items())
    limit = contract.get("limit", 5000)
    if type(limit) is not int or not 1 <= limit <= 20000:
        raise ValueError("结果上限须为 1 至 20000")
    suffix = ""
    if dims:
        expressions = ", ".join(reference(value) for value in dims.values())
        suffix = f" GROUP BY {expressions} ORDER BY {expressions}"
    result = (f'WITH {", ".join(ctes)} SELECT {", ".join(values)} FROM "base" '
              f'{" ".join(bindings)}{suffix} LIMIT %s')
    return Prepared(Query(result, tuple(params) + (limit + 1,)), tuple(checks), tuple(dims), tuple(measures), limit)
