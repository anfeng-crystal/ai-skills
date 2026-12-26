# 后端流程与执行证据

先按需求选下表的一行，用任务当前环境、对象和版本建立独立证据目录。把原件、预期、已授权操作范围和回退方法记在执行记录里。预期由业务规则和用户确认的基线确定。执行时沿用[平台命令的授权范围](../../kingdee-platform/references/platform-cli.md#写入与超时恢复)，通过[平台命令索引](../../kingdee-platform/references/platform-cli.md#命令索引)取得导出、回执及回读。每个动作保留原操作标识。不要为补证重复写入。

| 任务 | `--workflow` | 目录内必须有 | 重点 |
| --- | --- | --- | --- |
| 按类型分组的班组编码与保存 | `team-number` | `coding.json` 和 `serial.json` | 保存后重新导出，验证独立页、重绘、换公司、换类型和逆序保存。只验某个子项时用单清单，明确未覆盖部分 |
| 跨端新增、修改与状态同步 | `sync` | `events.json` | 分方向列出全部预期动作。核同一事件的业务键、终态、两库状态及修改时间。补写不能代替失败的发布 |
| 元数据导入前 | `release` | `bindings.json` 含 `proposal` | 拟导入包和同批风险分开。先排除 `excluded_from_proposal`，剩余仅待复核。现场缺少运行证据时停在审核 |
| 指定对象回退后 | `rollback` | `bindings.json` 含 `restore`、`after` | 执行前按授权确定恢复对象和原件。回读本批全部内容，已恢复项和未处理风险分别列出 |
| 中断、超时或切换异常 | `resume` | `transition.json` | 先查原操作。`READ_BACK` 继续查原记录，`ALREADY_DONE` 复用结果，`STOP` 停止，`STOP_AND_REVIEW_RESTORE` 先止损并核对原件、权限 |
| 同口径报表性能与导出验收 | `report` | `report.json` 和两份 CSV | 保留默认临时表优化和正常事务。确认目标版本，分开首查、复查、导出确认及取数，逐格对照审核件 |

从 Skill 根目录执行。用目标流程替换示例中的 `sync`。退出码 0 限于当前输入的断言。1 先核对 `issues`，2 先修复输入。缺少必需清单不能改用更窄的检查宣布整项通过。缺少采集条件时标注该环节未验证。`CHECK_AUTHORIZATION` 仅表示核对是否已有操作权限。脚本不执行写入、重试、发布或回退。

```sh
python3 scripts/kingdee-accept.py --workflow sync "<证据目录>"
python3 scripts/kingdee-accept.py "<单项清单.json>"
```

没有脚本覆盖的交付条件继续按原流程验收，包括真实运行版本、门户入口、权限、历史数据和负例。保留本次证据位置、脚本结果、未验证范围和下一步，不拿旧材料证明当前状态。

## 清单约定

使用 UTF-8 JSON。路径相对清单所在目录。下列例子展示结构。所有预期、标识和实际回执应由本次证据填充。不要把凭据、个人信息、页面原文或生产样本放入清单。检查只输出短标识、字段问题与状态，不在线写入。退出码 0 表示本次断言全部满足，1 表示存在拦截项，2 表示格式或材料无效。

## 配置保存回读

`coding` 使用变更前确认的对象清单、目标设计版本和保存后重新导出的 ZIP。脚本从实体设计的 BaseEntity 核对所属对象、版本与唯一 CodeNumber 开关。表单值或候选包不能替代重新导出。原界面未保存内容需事前保留。

```json
{"kind":"coding","expected":{"entity_a":"12345"},"exports":["readback/entity_a.zip"]}
```

## 流水一致性

`serial` 适用按类型分组、公司前缀和类型简码加四位流水的规则。每个新增页记录服务端分组、实际前缀、业务简码、展示或保存值、当步新增取号次数和保存时服务端预留校验。换公司仍属同组时流水不动。另测多人交错、重绘、失效及换类型。未预览的独立保存应取一次标准号。

```json
{"kind":"serial","steps":[
 {"page":"one","type":"A","company":"X","short":"BC","number":"X-BC-0001","op":"preview","allocations":1},
 {"page":"one","type":"A","company":"Y","short":"BC","number":"Y-BC-0001","op":"preview","allocations":0},
 {"page":"one","type":"A","company":"Y","short":"BC","number":"Y-BC-0001","op":"save","allocations":0,"held":true}
]}
```

## 事件双库验收

`events` 用业务动作发起前固定的方向、版本、动作、脱敏记录键和需要比较的字段，关联平台实例明细及两库回读。重投和补写必须另起动作。有确定预期时，在 expected 的每项中用 values 固定字段值，避免两边同时写错也通过。每项只有一条终态记录，两个动作不能复用同一实例。统一时区和精度，保留毫秒，不能用事件时刻替代修改时间。删除验收还需单独核对目标键缺失、明细和孤儿记录，不将重置当成撤销。

```json
{"kind":"events",
 "expected":[{"id":"a","direction":"site-dev_to_hub-prod","version":"42","action":"save","record":"r1","fields":["state","lines"],"values":{"state":"A","lines":3}}],
 "observed":[{"id":"a","direction":"site-dev_to_hub-prod","version":"42","action":"save","record":"r1","instance":"i1","mode":"EVENT","status":"Complete",
   "source":{"modified":"2026-12-18T10:00:00.000+08:00","state":"A","lines":3},
   "target":{"modified":"2026-12-18T10:00:00.000+08:00","state":"A","lines":3}}]}
```

## 发布依赖与局部回退

`bindings` 按整个批次读取 ZIP 内部实体标识和命名空间内的 ClassName，兼容只有布局的包。将目标分支固定为完整 Git 提交，包含所有相关主源码仓库。运行 JAR 必须来自目标部署版本。缺证的原有类、缺源码的新增类分开列出。`proposal` 是希望放行的子集，`excluded_from_proposal` 为必须从该清单拦住的项，`remaining_for_review` 仅供其他检查继续，不能授权发布。

```json
{"kind":"bindings","prefix":"example.","before":["original/a.zip"],"absent":["b"],
 "candidate":["dev/a.zip","dev/b.zip"],"proposal":["a","b"],
 "repositories":[{"path":"project","commit":"0123456789012345678901234567890123456789"}],
 "runtime_jars":["deployed/business.jar"]}
```

回退时在同一清单追加 `restore` 指定有原件的实体编码数组，以及 `after` 全批实际回读的 ZIP 路径数组。指定项原件字节必须一致，其余项保持候选原样。若平台重导出重排 ZIP，需再比较各 XML 与实际挂载，不能直接按压缩差异宣称恢复失败。另查未回退包中新增且缺失的引用，阻断对应部署并列为待处置，不直接删除。

## 超时、重入及恢复

`transition` 使用原操作 ID 与同环境、同对象回执，`expected` 和 `actual` 为可验证的发布版本或配置指纹。可用阶段有 new、submitted、timeout、completed、failed、restored。没有回读就不填 observed。新请求已确认不存在时只返回 CHECK_AUTHORIZATION。出现异常先停相关写入，保留执行前版本与绑定，按已有授权恢复。恢复后需核对原基线且本次异常候选停止，observed 中 candidate_active 必须为 false。

```json
{"kind":"transition","environment":"dev","target":"entity_a","request":"r42","state":"timeout","expected":"v2","baseline":"v1",
 "observed":{"environment":"dev","target":"entity_a","request":"r42","status":"Complete","actual":"v2"}}
```

## 报表

以已审核工作表和本次独立新导出生成两份 UTF-8 CSV。适用于单行表头、每行一条记录的单表。保持行列顺序、前导零、空值、数值精度及时间格式一致。按相同规则脱敏，固定审核件 CSV 的 SHA-256，禁止用新导出反填。脚本核对表头、条数和所有单元格，差异只显示位置。原表公式、样式、合并表头及多表关联需单独核对。

`report.json` 中的 `version` 为经核实的目标运行版本，`scope` 为同一账号权限、范围及筛选条件的脱敏标识。四条 `samples` 按 `first`、`repeat`、`confirm`、`download` 排列，每条使用实际回执，`seconds` 为秒数字符串。前两条还要填写实际数据行数 `rows`。服务重启后另建一批，禁止把二次查询当作首次。两段导出请求之和不能代替端到端耗时。

以下展示一条测量记录，缺任一阶段不能通过。

```json
{"id":"q1","stage":"first","session":"s1","version":"v2","scope":"g1","transaction":"normal","temporary_table":"default","status":"Complete","seconds":"2.70","rows":2}
```

完整清单另有 `kind` 值 `report`、`baseline` 和 `export` 两个 CSV 路径、`baseline_sha256` 以及上述 `version`、`scope`、`samples`。
