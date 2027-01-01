# 后端流程与执行证据

先按需求选下表的一行，用任务当前环境、对象和版本建立独立证据目录。把原件、预期、已授权操作范围和回退方法记在执行记录里。预期由业务规则和用户确认的基线确定。执行时沿用[平台命令的授权范围](../runtime/kingdee-platform/references/platform-cli.md#写入与超时恢复)，通过[平台命令索引](../runtime/kingdee-platform/references/platform-cli.md#命令索引)取得导出、回执及回读。每个动作保留原操作标识。不要为补证重复写入。

| 任务 | `--workflow` | 目录内必须有 | 重点 |
| --- | --- | --- | --- |
| 回归范围 | `regression` | `regression.json` | 按依赖和已有结果选择下一步 |
| 操作前后对账 | `delta` | `delta.json` | 在同一业务范围内按主键比较，另查未预期的改动 |
| 标准单据新增与首次保存 | `native-number` | `native-number.json` | 同类标准单据有效挂载，新增至查库五处一致，保存主键一致 |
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

单装目录自带菜单、平台、路由和验收入口。运行 `python3 scripts/kingdee-platform.py --help` 或 `python3 scripts/kingdee-menu.py --help` 查看命令。按[前置数据流程](preparation.md)区分主键和单号。

上下游按业务键独立复算，核对修改、撤销、重复操作及部分失败后的合计和业务值。报表可用[独立复算](../runtime/kingdee-platform/references/native-reconcile.md)。缺失或失败逐项处理，补写不能抵扣。

## 清单约定

使用 UTF-8 JSON。路径相对清单所在目录。下列例子展示结构。所有预期、标识和实际回执应由本次证据填充。不要把凭据、个人信息、页面原文或生产样本放入清单。检查只输出短标识、字段问题与状态，不在线写入。退出码 0 表示本次断言全部满足，1 表示存在拦截项，2 表示格式或材料无效。

## 回归范围

有独立的验收清单时，先按已确认的入口、角色和动作拆出必测项。用原反馈行号或用例标识逐项对应，勿从已执行记录反推范围。原页和重开可以有不同结果，分别编号。范围变化时同步更新预期版本和受影响的用例。

实测与离线证据分开。每个场景列出会改变其结果的上下游版本、角色、数据状态及预期版本。用稳定标识或摘要，避免将一次构建时间当作全部用例的变更。将以下格式保存为 `regression.json`，用 `--workflow regression` 只读判定。样例中的文件应换为实际回执。

```json
{"kind":"regression","versions":{"form":"v1","submit":"v2","role":"applicant"},
 "requiredCases":["open","submit"],
 "cases":[{"id":"open","depends":["form","role"],"attempts":[
   {"versions":{"form":"v1","role":"applicant"},"result":"pass","evidence":"open.json"}]},
  {"id":"submit","depends":["submit","role"],"attempts":[
   {"versions":{"submit":"v1","role":"applicant"},"result":"fail","evidence":"error.json"}]}]}
```

`requiredCases` 为非空且无重复的用例标识数组。标识缺失会报 `missing_case` 并返回 `BLOCK`，额外用例照常检查。`total` 只计已列用例。省略或传 `null` 时仅检查 `cases` 内的项目。

`run` 是已列但未执行项。`reuse` 要求最近一次通过、依赖完全一致且目录内回执非空。`retest` 表示版本、数据、前提有变或旧回执缺失，先补查原结果再决定是否需重做。`diagnose` 要求先查原失败。`blocked` 等待权限或环境条件改变。工具只核清单、条件和回执是否存在，业务断言仍由对应入口验证。不得自动重放业务写入。

按业务前置关系排列用例。执行记录按时间追加，可省略 `round`。同一条件下的失败先查原 Trace 和持久状态，结果不明先用 `resume` 回读。现场写入另核当前身份、权限、版本和数据状态。

## 标准单据编号

仅用于同类标准单据已核实配置了新增预览、保存和提交取号的场景。按[标准单据新增与首次保存](../runtime/kingdee-platform/references/native-numbering.md#标准单据新增与首次保存)采集同版运行挂载和原始页面证据。`form` 是表单插件次数，其余键是对应操作的有效编码插件次数。清单示意如下。

```json
{"kind":"native-number",
 "reference":{"form":"standard_bill","bindings":{"form":1,"save":1,"submit":1,"submitandnew":0}},
 "target":{"form":"target_bill","bindings":{"form":1,"save":1,"submit":1,"submitandnew":0}},
 "cases":[{"first_save":true,"opened":"A/01","saved":"A/01","listed":"A/01","reopened":"A/01","persisted":"A/01","saved_id":"101","persisted_id":"101"}]}
```

新增未录入时读 `opened`，其余四项分别取自保存、列表、重开和查库。主键分别取自成功回执和独立持久化查询，按字符串比较。同一记录不能充作两次新增。缺值或占位不能通过，号码格式由目标规则决定。重试记录用 `first_save=false`，保留原失败，不计首次通过。脚本只读核对提供的值，不验证采集来源，仍须保存原始证据。

## 配置保存回读

`coding` 使用变更前确认的对象清单、目标设计版本和保存后重新导出的 ZIP。基础资料与单据均可单独执行 `python3 scripts/kingdee-accept.py coding.json`。仅按班组分组取号的专项场景才使用 `team-number` 和其特定分段断言。脚本从实体设计的 BaseEntity 或 BillEntity 核对所属对象、版本与唯一 CodeNumber 开关。表单值或候选包不能替代重新导出。原界面未保存内容需事前保留。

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

只审挂载时，直接按清单核对源码、运行包和依赖，只拆查报告未解释的关系。完整上线审核还要按同版模板核对最终包，页面包用 `metadata review-formulas`，纯实体包另审实体规则。逐项核对功能权限、数据授权、界面与业务规则、操作校验、脚本和插件。按最终差异和已确认需求选样。导入后核对回执及生效版本，需比对平台产物时重导受影响包，从真实入口复验联动和保留行为。

`bindings` 逐包读取单个 `.dym` 的对象标识和 `prefix` 下的 `ClassName`，兼容独立布局。用各相关仓库的完整目标提交和目标实例实际部署的 JAR 比对本批候选。缺证的既有类与新增类分别列出。`dependency_links` 各行依次是引用方、关系、目标内码和受影响对象。`dependency_risks` 追溯批内 `ParentId`、`InheritPath` 和 `EntityId` 指向的受阻祖先或共享实体。字段中的 `BaseEntityId`、`BillEntityId` 只提示兼容性。批外祖先、动态调用、其他命名空间及各实例是否已加载须另核。

`proposal` 指拟导入对象。`excluded_from_proposal` 为需拦截项，`remaining_for_review` 仅待复核。整批有阻断时，独立项分开核定依赖后再预检。需要把证据带入平台命令时，在清单填实际 `environment`（`dev` 或 `prod`），将 `--workflow release` 的标准输出存为新文件。仅使用命中项目类且整批通过的报告。`proposed_sha256` 绑定拟导入 ZIP。目标部署、范围或包变化后重新核实。

```json
{"kind":"bindings","environment":"prod","prefix":"example.","before":["original/a.zip"],"absent":["b"],
 "candidate":["dev/a.zip","dev/b.zip"],"proposal":["a","b"],
 "repositories":[{"path":"project","commit":"0123456789012345678901234567890123456789"}],
 "runtime_jars":["deployed/business.jar"]}
```

回退时在同一清单追加 `restore` 指定有原件的实体编码数组，以及 `after` 全批实际回读的 ZIP 路径数组。指定项原件字节必须一致，其余项保持候选原样。若平台重导出重排 ZIP，需再比较各 XML 与实际挂载，不能直接按压缩差异宣称恢复失败。另查未回退包中新增且缺失的引用，阻断对应部署并列为待处置，不直接删除。

## 操作前后对账

从原操作的授权记录查询取得同范围的单头、分录、来源行、库存和反写，按需包含前后两个来源。用 `--workflow delta` 核对 `delta.json`。独立预期列出发生变化或必须存在的记录，使用完整的投影行。仅在一侧声明表示新增或删除。其余行应不变，按键比较，不依赖返回顺序。空预期数组用于全表不变，不能证明必须存在的记录已查到。主键、精确小数统一成规范文本，时间等无关列在两侧按同一口径剔除。

```json
{"kind":"delta","environment":"dev","request":"r","target":"bill",
 "tables":[{"id":"lines","keys":["doc","line"],"before":[{"doc":"x","line":"a","qty":"2"}],"after":[{"doc":"x","line":"a","qty":"1"}]}],
 "before":{"phase":"before","environment":"dev","request":"r","target":"bill","tables":[{"id":"lines","rows":[{"doc":"x","line":"a","qty":"2"}]}]},
 "after":{"phase":"after","environment":"dev","request":"r","target":"bill","tables":[{"id":"lines","rows":[{"doc":"x","line":"a","qty":"1"}]}]}}
```

每个操作独立绑定请求。拒绝、重复点击或回滚要核对业务原因及完整的无变化范围。并发要逐请求检查返回，再对共同的前后快照核对净变化。输出列出表、主键和差异字段。已脱敏且需要核全表或列出预期与实值时，一次运行 `python3 scripts/kingdee-accept.py --workflow delta --values 证据目录`。按 `coverage` 核表名、键、前后行数、变动行数、异常数与各表结果，包括没有变化的表。按 `differences` 查不符字段。两侧均为空只表示空集相符，必有行仍需列入独立预期。未列的键表示该侧无此字段。不能仅凭净变化断定哪个请求成功。

## 超时、重入及恢复

`transition` 使用原操作 ID 与同环境、同对象回执，`expected` 和 `actual` 为可验证的发布版本或配置指纹。可用阶段有 new、submitted、timeout、completed、failed、restored。新清单可同时在原单和回读中给出 application、action、contentSha256，三者一起校验，摘要为原制品 SHA-256。新制品使用自己的请求号。旧回执不可复用，原写入结果未知仍须独立回读。Running 只等待，超时且未查到记录不等于没执行。没有回读就不填 observed。新请求已确认不存在时只返回 CHECK_AUTHORIZATION。出现异常先停相关写入，保留执行前版本与绑定，按已有授权恢复。恢复后需核对原基线且本次异常候选停止，observed 中 candidate_active 必须为 false。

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

## 数量失焦检查

用 `python3 scripts/kingdee-accept.py quantity.json` 检查脱敏实录。按业务定义指定失焦预期，`preserve` 保留数值，`reject` 明确拒绝，`defer` 允许保存时再校验。三者均不接受静默改值。明确拒绝时填 `rejected=true` 和 `messageRef`。输入方式填 `keyboard`、`paste` 或 `edit`。仅当同版样板和业务规则确认表头及页尾须以相同格式展示同一数值时，填写 `expectedDisplay`、`head`、`footer`。空值、删末行和真实零要分别从现场核对。此检查不证明保存和重开。

`{"kind":"quantity","steps":[{"id":"line-edit","method":"paste","input":"0.5","blur":"1","expected":"defer"}]}` 会报告 `silent_value_change`。
