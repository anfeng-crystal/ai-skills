# 多表只读复算与报表对账

从目标业务工程执行 `kingdee-platform.py --env dev reconcile run`。`--env prod` 使用同一命令和当前工程的生产配置，前提是已有明确只读授权。命令直接用当前环境的只读数据连接，并在同一数据库快照内检查关联粒度、执行独立复算。使用数据范围、业务字段和关系配置建立预期。报表插件、接口响应、页面导出作为被核对象。

## 按源单粒度编写契约

根据已确认的实体、表列映射和授权范围填写契约。`env` 必须等于命令环境。`route` 填工程已配置的业务库路由，显式传 `null` 可读该环境的元数据库。表名使用 `schema.table`，不接受 SQL 片段。一次复算在单一数据库中执行。

下面示例按获准组织、日期区间汇总发出数量与已生效归还。`base` 是每条原出库分录，`on` 的键是 `base` 的字段，值是关联表字段。`many` 关联先按关联表键预聚合再加入主查询。该关联的来源键仍须唯一，避免乘算数量。`one` 拒绝当前范围内同键多行。每个来源的 `filters` 在加入或聚合前执行。`left` 保留主行，`inner` 要求关联行存在。

```json
{
  "env": "dev",
  "route": "business",
  "base": {
    "table": "public.example_issue_line",
    "filters": [
      {"field":"org_id", "op":"eq", "value":"review_org"},
      {"field":"business_date", "op":"between", "value":["2026-01-01", "2026-01-31"]}
    ]
  },
  "joins": [
    {
      "alias": "returns",
      "table": "public.example_return_line",
      "kind": "left",
      "cardinality": "many",
      "on": {"line_id":"issue_line_id"},
      "filters": [{"field":"status", "op":"eq", "value":"C"}],
      "aggregate": {"quantity": {"op":"sum", "field":"quantity"}}
    }
  ],
  "groupBy": {"tool":"base.tool_id"},
  "measures": {
    "issued": {"op":"sum", "field":"base.quantity", "zero":true},
    "returned": {"op":"sum", "field":"returns.quantity", "zero":true}
  },
  "limit": 5000,
  "actual": {
    "rowsPath": ["data", "items"],
    "totalPath": ["data", "totalCount"],
    "columns": {"tool":"toolId", "issued":"issueCount", "returned":"returnCount"},
    "require": [{"path":["status"], "equals":true}, {"path":["errorCode"], "equals":"0"}]
  }
}
```

- `eq`、`ne`、`gt`、`ge`、`lt`、`le` 传单值。`between` 含两端，`in` 接受数组。`is_null` 和 `not_null` 不带 `value`。时间戳按自然日筛选时可用 `ge` 首日零点加 `lt` 截止次日零点。
- `sum`、`count`、`min`、`max` 可作为数值统计。指定 `field` 的 `count` 只计非空值。`zero:true` 将该统计的 SQL NULL 转成零。无分组时总计是单行，有分组时无记录返回空数组。默认上限 5000 行，超过限制应缩小范围。
- 并列两张一对多表，各自设 `many` 并在 `aggregate` 中按自身粒度定义统计。主表数量按来源记录累加。需要按两层关系计算时，先选择能代表业务作用粒度及其持久键的主表，不以行号、名称或显示编码替代已确认的关联键。

## 先存独立快照，再交叉核对

```sh
python3 scripts/kingdee-platform.py --env dev reconcile run --contract report-contract.json > before.json
python3 scripts/kingdee-platform.py --env dev reconcile run --contract report-contract.json \
  --before before.json --actual report-after.json > verification.json
```

`expected` 是按源单复算的结果。`actualChecked` 表示本次是否提供报表实值。同一契约可用 `--before` 对照经批准的业务动作之后的变更结果，复算始终只读。`changesSinceBefore` 列出新增、缺失与变动组。`differences` 按业务分组逐项比较报表值，忽略数组顺序，保留重复分组、缺项、额外项及 NULL 与零的区别。指标以十进制比对，结果存在差异时退出码为 1。

## 用现有授权报表接口取实值

先按 [OpenAPI 只读查询](../runtime/kingdee-openapi-client/references/query-and-probe.md#联机核验一页业务数据) 核对目标环境实际登记、授权、筛选、当前运行版本和全部页。用既有获准客户端保存当前报告的完整 JSON 响应，或由获准导出的报表结果转换为同一 JSON 明细契约，再传 `--actual`。`rowsPath` 指向行数组，`columns` 将每个复算字段映射到报表字段。对状态、筛选或数据范围可用 `require` 检查实际响应字段。提供行数的接口用 `totalPath` 验证全量，分页时先保留同一条件的全量行。只有一页的情况下要按该页的明确范围对账，不能用一页冒充全量。此命令不会发起平台登录、接口请求或权限变更。真实报表调用、身份和导出链路的验收仍以现场报告或已有授权客户端回执为准。
