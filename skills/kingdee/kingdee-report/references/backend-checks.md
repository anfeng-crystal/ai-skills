# 报表

以已审核工作表和本次独立新导出生成两份 UTF-8 CSV。适用于单行表头、每行一条记录的单表。保持行列顺序、前导零、空值、数值精度及时间格式一致。按相同规则脱敏，固定审核件 CSV 的 SHA-256，禁止用新导出反填。核对表头、条数和所有单元格，差异只显示位置。原表公式、样式、合并表头及多表关联需单独核对。

`report.json` 中的 `version` 为经核实的目标运行版本，`scope` 为同一账号权限、范围及筛选条件的脱敏标识。四条 `samples` 按 `first`、`repeat`、`confirm`、`download` 排列，每条使用实际回执，`seconds` 为秒数字符串。前两条还要填写实际数据行数 `rows`。服务重启后另建一批，禁止把二次查询当作首次。两段导出请求之和不能代替端到端耗时。

以下展示一条测量记录，缺任一阶段不能通过。

```json
{"id":"q1","stage":"first","session":"s1","version":"v2","scope":"g1","transaction":"normal","temporary_table":"default","status":"Complete","seconds":"2.70","rows":2}
```

完整清单另有 `kind` 值 `report`、`baseline` 和 `export` 两个 CSV 路径、`baseline_sha256` 以及上述 `version`、`scope`、`samples`。
