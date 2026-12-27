# 自然语言意图到场景路由

用户要求评审本 Skill 范围内的苍穹需求文档或技术方案时，先按 [需求与技术方案评审](../references/requirements-review.md) 组织意见；文档中出现“审核、下推、接口”等词只用于识别待审场景，不自动转为实施请求。

## 先确认业务规则的承载方式

业务需求尚未确定实现方式时，先把复合语句拆成独立条件，分别核对目标版本的现有配置与原生能力。例如“提交时原因必填，结束日期不得早于开始日期”包含两条规则；一条已有配置覆盖，不代表另一条可以省略或必须写进同一个插件。

- [默认值、状态与授权](../references/query-dataset.md#默认值状态与授权)、F7、必录/唯一性、编号、字段计算、分录汇总、条件显隐和角色权限，先查相应元数据、编码规则、公式/汇总及权限配置是否覆盖本次要求的入口和时机；仅有功能名称或文档示例不证明目标环境已配置并生效。
- 跨字段比较、单据状态或金额条件本身不证明需要插件。配置已完整覆盖的部分复用现状；缺少表达能力、时机或已要求入口覆盖时，才为不足部分选择插件，并说明具体缺口。
- 页面显隐不替代数据权限，页面校验不自动覆盖接口、导入或后台操作；只核对需求实际要求的入口，不默认扩展验证链路。
- 已明确的局部插件修复沿用现有职责边界；发现配置可替代只是设计依据，不据此重构无关实现。需要新增或修改元数据时交 `kingdee-metadata-change`，沿用原任务授权。

对配置未覆盖的部分，按触发时机和界面选择[主场景](decision-matrix.md)，只补实际需要的能力。复合任务按动作拆开判断。

## 路由三问

### 1. 先看“时机词”

| 用户常说的话                                   | 优先翻译为 | 对应矩阵 |
|------------------------------------------|---|---|
| 保存前 / 提交时 / 审核时 / 反审核时 / 操作时 / 校验不通过不让继续 | 操作链上的校验、补值、拦截 | [`#op-plugin`](decision-matrix.md#op-plugin) |
| 下推时 / 选单时 / 来源单据带出 / 转换规则                | 单据转换阶段处理 | [`#convert-plugin`](decision-matrix.md#convert-plugin) |
| 用户口头说“反写” / 回写上游 / 更新来源状态                | 默认先按“更新关联实体”理解，不直接等于反写插件 | 继续结合主动作判断是操作插件、转换插件，还是明确的反写插件 |
| 明确指定“反写插件” / 明确要求挂在 BOTP 回写阶段            | 反写阶段处理 | [`#writeback-plugin`](decision-matrix.md#writeback-plugin) |
| 打开页面时 / 页面初始化时 / 字段值改变 / 点击按钮时 / F7 过滤时  | 前端交互阶段处理 | 继续看“载体词”决定是表单、单据还是列表插件 |
| 定时执行 / 每天跑一次 / 后台批处理 / 异步任务              | 后台任务 | [`#task-plugin`](decision-matrix.md#task-plugin) |
| 在苍穹提供接口，接收外部系统回调 | 服务端 OpenAPI 控制器。消费已有接口用 `kingdee-openapi-client` | [`#openapi-plugin`](decision-matrix.md#openapi-plugin) |
| 打印时 / 套打时                                | 先区分模板公式/绑定与插件取数；仅配置不足部分进入打印插件 | [`#print-plugin`](decision-matrix.md#print-plugin) |
| 导入时 / 批量导入时                              | 导入插件 | [`#import-plugin`](decision-matrix.md#import-plugin) |
| 审批流节点 / 工作流动作                            | 工作流插件 | [`#workflow-plugin`](decision-matrix.md#workflow-plugin) |

### 2. 再看“载体词”

当前一步落到“前端交互阶段处理”时，再用载体词确定主场景：

| 用户常说的话 | 优先翻译为 | 对应矩阵 |
|---|---|---|
| 表单上 / 页面上 / 打开窗口 / 字段联动 / 控件显示隐藏 | 表单插件 | [`#form-plugin`](decision-matrix.md#form-plugin) |
| 单据界面 / 单据头体 / 审核提交按钮 / 单据字段联动 / 分录操作（增行、删行、遍历分录） | 单据插件 | [`#bill-plugin`](decision-matrix.md#bill-plugin) |
| 列表上 / 列表按钮 / 多选批量 / 批量处理 | 列表插件 | [`#list-plugin`](decision-matrix.md#list-plugin) |
| 左边树右边表 / 树节点切换右侧数据 | 树列表插件 | [`#tree-plugins`](decision-matrix.md#tree-plugins) |
| 报表过滤条件界面 / 报表表单 | `kingdee-report` 的界面插件 | [`#report-form-plugin`](decision-matrix.md#report-form-plugin) |
| 报表取数 / 动态列 / 自定义数据源 | `kingdee-report` 的取数插件 | [`#report-data-plugin`](decision-matrix.md#report-data-plugin) |

### 3. 最后补“能力词”

| 用户常说的话 | 追加能力 | 对应矩阵 |
|---|---|---|
| 打开页面 / 弹窗 / 新页签 / 跳详情页 | 视图打开与跳转 | [`#view-handler`](decision-matrix.md#view-handler) |
| 查数据 / 聚合 / 统计 / ORM / DataSet | 查询与存取 | [`#query`](decision-matrix.md#query) |
| 基础资料编码名称 / 引用类型 / 管控策略 / 分配 | 基础资料 | [`#basedata`](decision-matrix.md#basedata) |
| DynamicObject / 安全取值 / 序列化 | 数据包操作 | [`#dynamic-object`](decision-matrix.md#dynamic-object) |
| 实体元数据 / 字段路径 / DBRoute | 元数据与结构 | [`#entity-metadata`](decision-matrix.md#entity-metadata) |
| 分录行数据 / 增删分录行 / 遍历分录 / createNewEntryRow / getEntryRowEntity | 数据包操作 | [`#dynamic-object`](decision-matrix.md#dynamic-object) |
| 弹性域 / Flex | 弹性域 | [`#flex-prop`](decision-matrix.md#flex-prop) |
| 附件上传下载复制 | 附件与文件 | [`#attachment`](decision-matrix.md#attachment) |
| 邮件 / 消息 / 企业微信 / 短信 | 消息通知 | [`#message`](decision-matrix.md#message) |
| 组织权限 / 登录组织 / 上下文判定 | 上下文判定 | [`#request-context`](decision-matrix.md#request-context) |
| 异步线程 / 跨线程身份恢复 | 并发上下文恢复 | [`#thread-context`](decision-matrix.md#thread-context) |
| 业务拓展点 / 业务扩展点 / SDK 扩展接口 / 扩展场景编码 / Java 示例 | 业务拓展点查询 | [`#business-extpoints`](decision-matrix.md#business-extpoints) |

## 常见误判修正

- “审核页面上拦截”若要求审核动作一律生效，查[操作插件](decision-matrix.md#op-plugin)。页面改值后即时提示查表单或单据。列表批量审核要区分选中行和原审核操作。
- “反写”先查主动作是否只需更新关联单据。明确指定 `WriteBackPlugIn` 或 BOTP 回写阶段再选[反写插件](decision-matrix.md#writeback-plugin)。
- 无插件时机的普通取数直接查[实体查询](../references/query-dataset.md)。只查类或方法签名用 `kingdee-sdk-helper`。标准业务扩展点用[业务拓展点查询](decision-matrix.md#business-extpoints)，模块绑定审计和治理排序用[扩展点盘点](../references/extension-inventory.md)。可从离线材料开始，在线查询按[环境和授权](../references/rules/workflow.md)执行。

## 仍然模糊时

主场景无法匹配时，按[未命中兜底](decision-matrix.md#fallback)核对项目证据和待确认项。
