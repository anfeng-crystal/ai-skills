# 报表入口与计算约定

## 1. 表格、树节点与界面交互

| 需求 | 入口与返回值 |
| --- | --- |
| 表格取数、动态列 | AbstractReportListDataPlugin（[plugin-report-data](../runtime/kingdee-cosmic/references/base/plugin/plugin-report-data.md)） 的 `query(ReportQueryParam, Object)` 返回 `DataSet`，列定义另查 `getColumns` |
| 左树节点 | `AbstractReportTreeDataPlugin.query(ReportQueryParam, String)` 返回 `List<TreeNode>` |
| 选择条件、表头、列事件、导出 | AbstractReportFormPlugin（[plugin-report-form](../runtime/kingdee-cosmic/references/base/plugin/plugin-report-form.md)） 的相应事件 |

表格与树的签名已核对本地 7.0 依赖。节点参数、右表选中对象、首查时机和挂载按目标版本确认。构建左树时保留既有右表，右表过滤问题从选中对象的传递查起。普通单据树形列表用[Java 入口](../runtime/kingdee-cosmic/guide.md)。

表头菜单和查询区过滤容器各有事件。先核对用户实际操作的控件及筛选方案，已确认正常的条件保留原行为。穿透沿用原生列超链接和现有监听，按点击行的实际业务主键打开目标详情，核对无效行和重复注册。

### 授权范围与穿透

按单位和实际业务口径核对行、表头、列表、移动与导出的数值和显示精度。区分空值、隐藏零和真实零，按源数据精度复算后对照同版标准样板。穿透后确认来源行和执行进度，移除重复过滤脚本后仍要复测越权反例。

- 先核对查询、导出各自的功能权限及实际数据范围。各源按适用组织、已授权记录、有效状态与业务筛选取交集后再分组。查看权限不推出导出权。按本人筛选用已确认的用户引用主键，展示名、编码拼接值或同组织不能用来放行。不要为普通查询增设档案绑定。
- 未选可选条件、明确无权、取范围失败分开处理。无权不返回受限行，失败按原错误路径处理，不回退全量。日期含末日且字段带时间时，按业务时区取起日到末日次日零点前。分页、异步导出和恢复方案复用相同口径，权限变化后核对缓存结果。
- 明细按实际源实体、持久头键及所需行键定位。点击时核对目标查看权限、记录范围与行归属，按平台原生查看方式打开。无键、过期、无权及合计行不得误开首行。同一汇总对应多单时按既有业务设计返回受限明细或保留不可点击。排序、换页再点第二条同名记录，返回后核对筛选与选中行。直接打开目标也要验权。

## 2. 三层数据访问(报表只读)

表格取数用 `QueryServiceHelper.queryDataSet`，小型辅助集合可用 `query`，按缓存合同选 `BusinessDataServiceHelper.loadSingleFromCache`。按实体查询与平台例外（[query-dataset](../runtime/kingdee-cosmic/references/query-dataset.md)）核对字段、范围及授权。报表链不执行保存、操作服务或底层写入。

## 3. 无状态设计

筛选、权限范围、缓存和中间结果随本次请求传递。实例和静态字段不保存用户数据。`static final` 修饰的可变容器也会共享内容。

## 4. BigDecimal 财务计算

金额使用 `BigDecimal`，按约定精度和舍入方式做除法，用 `compareTo` 判断数值大小或等价。区分原始空值、未匹配、真实零和格式化展示。仅在业务公式要求时把该项按零计算，保留原列和导出语义。非法值不能静默改成零。

## 5. DataSet 单次消费

- 每个数据源使用独立查询标识。表达式判空用 `IS NULL`。按[实际粒度](architecture-patterns.md)选择聚合与关联顺序。
- 预览前先确定谁还需要完整结果。若要交给报表引擎，首次消费前 `copy()`，只读并关闭预览副本。读过首行再取迭代器或补复制可能抛错。复制即使只预览一行也可能读完整个源。
- 所核 7.0 的 `count(field, distinct)` 计字段非空值，第二参数控制去重。用 `1、null、1、3` 验证，分别得 3 和 2，均非总行数。计数会消费并关闭该数据集。`cache` 也按消费处理。
- 简单投影可复用同一 `Row`，推进游标前提取所需字段值。所核 `join` 直到 `finish()` 才建立输出依赖，构建中别提前关闭输入。共享源时一个分支结束不代表其他分支已完成。
- 异常或提前退出时释放自己持有的输入、副本与派生结果。返回给引擎的 DataSet 及其依赖上下文保持可读，见资源边界（[sdk-algo](../runtime/kingdee-cosmic/references/base/sdk/sdk-algo.md)）。

行访问器和消费行为参考 [Algo简介](https://dev.kingdee.com/open/detail/sdk/2377816588901431296)（Cosmic V8.0.1，更新于 2026-06-16，2026-09-26 已读正文）。该页区分单 Java 进程 Algo 与分布式 AlgoX。目标重载和资源交接按实际依赖核验。
