# 旧版查询工具迁移核对

旧 `db-query/libs` 的 JDBC/PowerShell、class 和 DTS 运行时未随 Skill 迁移。普通查询复用已有工具；若另行迁移，核对以下资产、JDK、连接模板及 OpenAPI scope/凭据合同。这些指纹不代表工具已安装。

| Source file | sha256 |
|---|---|
| `db-query/libs/ojdbc8-21.1.0.0.jar` | `0ffdd8cf8b5012ef3b3c810ddbbaafc7c14bdcf93324d2cab45b0de79b2bde19` |
| `db-query/libs/postgresql-42.7.5.jar` | `69020b3bd20984543e817393f2e6c01a890ef2e37a77dd11d6d8508181d079ab` |
| `db-query/libs/DbQuery$ConnInfo.class` | `b30b4a23528118812ec2468d3fad1896cc9d304d2518f3400cecb2b48d8585ab` |
| `db-query/libs/DbQuery.class` | `7ccaa17ac776000014fa4808587c8a8fc239044864e03551ff2e86fc9bc2289b` |
