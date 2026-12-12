# 苍穹源码交付检查

## 默认入口

- 逻辑、事件、平台调用或资源管理有变，检查受影响编译、场景、资源和业务行为。只改格式或注释核对差异。沿用已有等价结果，仅补缺项。
- 项目已指定构建或测试入口时直接使用。编译和用例未覆盖的场景与资源约束按差异检查。需要单跑 lint 时用 `python3 <SKILL_ROOT>/scripts/cosmic-post-lint.py <目标> --fix-hint`。
- 需要自动识别 Gradle 并串联 lint 时用 `python3 <SKILL_ROOT>/scripts/cosmic-post-check.py <目标> --fix-hint`。目标为受影响文件或目录。向上查找同层 build.gradle 和 settings.gradle，按模块编译。编译失败先修复，成功后继续 lint。非 Gradle 或 JDK 不兼容时只跑 lint，另核编译结果。
- 复用项目解释器与 wrapper。Windows 可用 `py -3` 和 `gradlew.bat`，POSIX wrapper 无执行位时用 `sh gradlew`，不改权限。解析缺件时按 [requirements.txt](../requirements.txt) 在隔离环境补齐，用该解释器带原参数复跑。

## 读写性能

报表和单据的查询、过滤、写入有改动时，对改动源码执行 `python3 <SKILL_ROOT>/scripts/cosmic-post-lint.py <源文件或源码目录> --fix-hint`。上面的 post-check 已包含此步。底层 DB 仅限极复杂场景，按[平台能力与例外](../references/query-dataset.md#底层-db-的适用条件)核实原因。例外标注格式由失败命令给出。

`STYLE-015` 检查逐行服务调用，包括权限查询、主键查询和删除。按[分批条件](../references/query-dataset.md#平台查询入口)核对改写。Java 的 `query` / `queryPrimaryKeys` 游标分页需确认本次过滤使用严格递增的 id、升序、正数上限，并按本页末项推进。对项目封装和未识别的分页写法，用实际调用次数复核。

性能修复验收在同一条命令加 `--compare-performance BEFORE.json AFTER.json`。每份实测记录填同口径的环境、可见范围、数据快照以及受影响场景。结构如下。

```json
{"context":{"environment":"dev","scope":"org-A/同权限同筛选","dataset":"snapshot-A"},"scenarios":{"手动查询":{"result":"实际导出.csv","metric":"calls","samples":[6,6,6]}}}
```

两份记录各自引用实际结果 CSV（路径相对记录文件）。指标可选 `calls`、`rows_read`、`elapsed_ms`，冷启动与热运行分开记录。门禁逐行逐列对账并比较各场景中位数，结果变化、指标退化或均未改善会失败。单据写入的 CSV 使用原操作结果及回读状态。缺少实测时报告已完成的源码检查和缺口。

## 差异验收

1. 从业务入口核对触发、正常结果、边界和失败后的状态。逻辑未接入、共用入口回退、资源泄漏、循环远程查询或未授权副作用须修复。用真实断言检查，不能只看编译或方法存在。
2. 新增类须能指出独立职责、实际复用或挂载要求。移除无适配的转发方法、没有调用的辅助代码、仅复制单处字段名的私有常量。保留必要的回调、兼容层与公共契约。
3. 方法保留动作和接收者尚未表达的业务对象。删除由类型、参数、调用前提重复表达的限定词和实现步骤。变量区分来源、目标、单位、主键和编码。只有口径确有不同才加限定词。新旧差异分开判断，不为历史提示扩改无关代码。

## 结果与恢复

- `--json` 的 stdout 为单个 JSON，构建与阶段提示在 stderr。编译失败或 lint ERROR 非零。用户要求严格校验、模板治理或验证来源留痕才加 `--strict`，仅增加 lint C 层来源检查，不改变编译。
- 按实际严重级别处理。新增 ERROR 须核实并解决，WARNING 按业务风险判断，INFO 供治理参考。遇到提示与目标 SDK 或实际执行不符，保留复核依据，不为消除提示改变业务行为。层级与严重级别的区别见[规则索引](../references/rules/post-check.md)。
- 按首个根因及位置修复，复跑受影响的检查。错误重复又无新证据时换路径核对，遇到新错误先定位新增影响，必要时撤回本轮对应改动。缺 SDK 或元数据依据只停相关改写；越出授权先确认。保留未解决错误、已做检查和最小缺口。

## 按需排查

JDK 兼容判断先读取项目声明的 `systemProp.jdk.version`、`systemProp.jdk_version` 或 `sourceCompatibility`，并区分构建启动 JVM、编译目标与部署运行 JVM。已有 JDK8 项目不因 wrapper 版本或新版公告被自动升级；实际启动 JVM 还须满足所用 wrapper 的要求，不能把 `sourceCompatibility=8` 当作 wrapper 必能在 JDK8 启动的证明。

[官方 JDK 调整公告](https://vip.kingdee.com/knowledge/specialDetail/218022218066869248?category=218024718795190528&id=767850225473553920&type=Knowledge&productLineId=29&lang=zh-CN)（更新于 2026-03-17 09:55）说明：苍穹 8.0 支持 JDK17 且为最后兼容 JDK8 的版本，8.0 公有云使用 JDK17、私有云仍可用 JDK8；未来 9.0+ 最低 JDK17。据此核对目标版本与部署形态，不默认“Java 8+”覆盖所有苍穹项目，不擅改旧项目构建目标或取消既有兼容性检查。脚本的 JDK 推断只是检查策略选择，不能代替平台兼容性结论。

- SDK 类名、方法签名和 `@Override` 在实现前用目标项目实际依赖、匹配目标版本的 SDK/JAR/Javadoc 确认；`cosmic-api-knowledge.py detail/search`、模板和 cheat-sheet 用于定位候选，编译也须使用匹配目标的依赖。复用本次已确认的证据，不再由 post-lint 的 `API-*` 规则兜底。
- `RESOURCE-004` 认可直接 `close()`、`DataSet` try-with-resources、返回/后续 DataSet 消费，以及词法作用域覆盖声明的 `try (AlgoContext ... = Algo.newContext())`；把上下文创建放在别的方法里不作为静态豁免。
