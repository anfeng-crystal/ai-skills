# OpenAPI 登记核对

以下示例用 `$PLATFORM_CLI` 表示项目可用的苍穹平台 CLI 脚本路径，在目标工程按已授权环境运行。

```sh
python "$PLATFORM_CLI" api-inspect /v2/app/query --registration
python "$PLATFORM_CLI" --env prod api-inspect /v2/app/query --expect-handler query --expect-custom-sort example
```

按完整路由唯一读取。已有 `sys` 映射时沿用它，只有 `eip` 时使用 `eip`。配置无效或查询失败时核对当前项目映射，不跨库重试。基础输出 `http_method`（旧字段 `method_name`）是 GET、POST 等 HTTP 方法。`--registration` 或任一预期参数另查 `handler_method`（登记方法名）、`custom_sort_code`（自定义分类）和 `group_code`（分组）。命令只读。两个分类引用独立，即便编码同名也不能混用。目标版本缺少对应表列时，按实际登记元数据核实，不能把基础查询成功当成分类通过。

预期不符时命令输出回读并以非零退出。另核对发布状态、启用状态和变更涉及的入参/出参。登记、部署和实际调用分别验收。集成云 Web API 或微服务登记使用各自的命令和字段。
