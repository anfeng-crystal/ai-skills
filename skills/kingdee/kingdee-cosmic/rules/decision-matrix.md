# 完整统一决策矩阵

从 [SKILL.md](../SKILL.md) 的精简索引命中场景后，只读对应 **1 个主场景卡片** 和 **0-1 个能力卡片**；不要整文通读。

如果用户原话还是业务描述、还没翻译成“操作插件 / 表单插件 / 基础资料能力”等技术场景，先读 [intent-routing.md](intent-routing.md) 做语义翻译。

> 入口类供检索。按项目实际依赖选择原生 SDK 或已有封装。

卡片、模板与示例用于定位候选；生成平台代码前按 [SKILL.md 的契约](../SKILL.md#契约) 复用已确认目标版本并核对本次 API，不以资料版本替换项目目标。

---

## 插件类

<a id="form-plugin"></a>
### 表单插件
- **关键词**: 表单 UI / 字段联动 / 控件交互
- **入口类**: `AbstractFormPlugin` · 项目已用的 `AbstractFormPluginExt` · `kd.bos.form.plugin.*` · `kd.bos.form` / `kd.bos.form.control`
- **按需参考**: [plugin-base.md](../references/adv/plugin-base.md) · [form-utils.md](../references/adv/form-utils.md)
- **原生 SDK**: [plugin-form.md](../references/base/plugin/plugin-form.md)
- **模板**: [FormPluginTemplate.java](../assets/FormPluginTemplate.java)
- **片段**: [ViewControlOpsSample](../assets/snippets/form/ViewControlOpsSample.java) · [F7FilterSample](../assets/snippets/form/F7FilterSample.java)

<a id="bill-plugin"></a>
### 单据插件
- **关键词**: 单据 UI / 审核提交按钮
- **入口类**: `kd.bos.bill.AbstractBillPlugIn` · 项目已用的 `AbstractBillPlugInExt`
- **按需参考**: [plugin-base.md](../references/adv/plugin-base.md) · [form-utils.md](../references/adv/form-utils.md)
- **原生 SDK**: [plugin-bill.md](../references/base/plugin/plugin-bill.md)
- **模板**: [BillPlugInTemplate.java](../assets/BillPlugInTemplate.java)
- **片段**: [OpenBillModalSample](../assets/snippets/form/OpenBillModalSample.java)

<a id="list-plugin"></a>
### 列表插件
- **关键词**: 列表 / 多选操作 / 批量
- **入口类**: `kd.bos.list.plugin.AbstractListPlugin` · 项目已用的 `AbstractListPluginExt`
- **按需参考**: [plugin-base.md](../references/adv/plugin-base.md)
- **原生 SDK**: [plugin-list.md](../references/base/plugin/plugin-list.md)
- **模板**: [ListPluginTemplate.java](../assets/ListPluginTemplate.java)
- **片段**: [ListPluginBasicSample](../assets/snippets/list/ListPluginBasicSample.java)

<a id="tree-plugins"></a>
### 树列表插件
- **关键词**: 左树右表（单据 / 基础资料）
- **入口类**: `AbstractTreeListPlugin` · `kd.bos.list`
- **按需参考**: [plugin-base.md](../references/adv/plugin-base.md)
- **原生 SDK**: [plugin-tree-list.md](../references/base/plugin/plugin-tree-list.md)
- **模板（单据）**: [TreeListPluginTemplate.java](../assets/TreeListPluginTemplate.java)
- **模板（基础资料）**: [StandardTreeListPluginTemplate.java](../assets/StandardTreeListPluginTemplate.java)
- **片段**: [TreeControlSample](../assets/snippets/form/TreeControlSample.java)

<a id="op-plugin"></a>
### 操作插件
- **关键词**: 审核 / 保存 / 状态流转 / 校验 / 回滚
- **入口类**: `kd.bos.entity.plugin.AbstractOperationServicePlugIn` · `OperationServiceHelper`（MQ/后台任务） · 项目已用的 `OpUtils`、`OperateChain`
- **按需参考**: [operate-chain.md](../references/adv/operate-chain.md)
- **原生 SDK**: [plugin-operation.md](../references/base/plugin/plugin-operation.md) · [sdk-dynamic-model-svc.md](../references/base/sdk/sdk-dynamic-model-svc.md)
- **模板**: [OpPluginTemplate.java](../assets/OpPluginTemplate.java)
- **片段**: [OpAddValidatorsSample](../assets/snippets/operation/OpAddValidatorsSample.java) · [OperationOptionBridgeSample](../assets/snippets/operation/OperationOptionBridgeSample.java)

<a id="convert-plugin"></a>
### 转换插件
- **关键词**: 下推 / 选单 / 来源追踪 / 转换
- **入口类**: `BotpUtils` · `kd.bos.entity.botp.runtime.*` · `AbstractConvertPlugIn`
- **按需参考**: [botp-convert.md](../references/adv/botp-convert.md)
- **原生 SDK**: [plugin-botp.md](../references/base/plugin/plugin-botp.md)
- **模板**: [ConvertPlugInTemplate.java](../assets/ConvertPlugInTemplate.java)
- **片段**: [BotpTracePushSample](../assets/snippets/botp/BotpTracePushSample.java)

<a id="writeback-plugin"></a>
### 反写插件
- **关键词**: 明确指定反写插件 / BOTP 回写阶段
- **入口类**: `AbstractWriteBackPlugIn` · `ConvertServiceHelper`
- **先读**: [plugin-writeback.md](../references/base/plugin/plugin-writeback.md)
- **相关业务调用**: 若还需下推/选单及 `BotpUtils`，读 [botp-convert.md](../references/adv/botp-convert.md)
- **模板**: [WriteBackPlugInTemplate.java](../assets/WriteBackPlugInTemplate.java)
- **片段**: [BatchQuerySample](../assets/snippets/query/BatchQuerySample.java)

<a id="report-form-plugin"></a>
### 报表插件
- **关键词**: 报表 / 数据分析 / 过滤容器
- **入口类**: `AbstractReportFormPlugin`
- **原生 SDK**: [plugin-report-form.md](../references/base/plugin/plugin-report-form.md)
- **模板**: [ReportFormPluginTemplate.java](../assets/ReportFormPluginTemplate.java)
- **片段**: [SampleReportFormPlugin](../assets/snippets/report/SampleReportFormPlugin.java)

<a id="report-data-plugin"></a>
### 报表取数插件
- **关键词**: 报表取数 / 动态列 / 自定义数据源
- **入口类**: `AbstractReportListDataPlugin` · `DataSet`
- **按需参考**: [query-dataset.md](../references/adv/query-dataset.md)
- **原生 SDK**: [plugin-report-data.md](../references/base/plugin/plugin-report-data.md) · [sdk-algo.md](../references/base/sdk/sdk-algo.md)
- **模板**: [ReportListDataPluginTemplate.java](../assets/ReportListDataPluginTemplate.java)
- **片段**: [SampleReportListDataPlugin](../assets/snippets/report/SampleReportListDataPlugin.java) · [DataSetQueryStatSample](../assets/snippets/query/DataSetQueryStatSample.java)

<a id="print-plugin"></a>
### 打印插件
- **关键词**: 打印 / 套打
- **先判断**: 字段拼接、条件显示或模板空白先核对当前模板公式、绑定及数据源；仅模板能力不足或已确认插件取数异常时进入插件实现。见 [模板与插件分工](../references/base/plugin/plugin-print.md#模板与插件分工)。
- **入口类**: `AbstractPrintPlugin`
- **原生 SDK**: [plugin-print.md](../references/base/plugin/plugin-print.md)
- **模板**: [PrintPluginTemplate.java](../assets/PrintPluginTemplate.java)

<a id="openapi-plugin"></a>
### OpenAPI 控制器
- **关键词**: OpenAPI / 外部集成
- **入口类**: `@ApiController` · `@ApiMapping` · `kd.bos.openapi.common.custom.annotation`
- **原生 SDK**: [plugin-openapi.md](../references/base/plugin/plugin-openapi.md)
- **模板**: [OpenApiControllerTemplate.java](../assets/OpenApiControllerTemplate.java)

<a id="task-plugin"></a>
### 后台任务
- **关键词**: 后台任务 / 定时 / 调度作业
- **入口类**: `AbstractTask`
- **原生 SDK**: [plugin-task.md](../references/base/plugin/plugin-task.md)
- **模板**: [TaskTemplate.java](../assets/TaskTemplate.java)
- **片段**: [ScheduleTaskSample](../assets/snippets/task/ScheduleTaskSample.java)

<a id="workflow-plugin"></a>
### 工作流插件
- **关键词**: 工作流 / 审批流
- **入口类**: `IWorkflowPlugin`
- **原生 SDK**: [plugin-workflow.md](../references/base/plugin/plugin-workflow.md)
- **模板**: [IWorkflowPluginTemplate.java](../assets/IWorkflowPluginTemplate.java)
- **片段**: [SampleWorkflowPlugin](../assets/snippets/workflow/SampleWorkflowPlugin.java)

<a id="import-plugin"></a>
### 导入插件
- **关键词**: 导入 / 批量导入
- **入口类**: `BatchImportPlugin`
- **原生 SDK**: [plugin-import.md](../references/base/plugin/plugin-import.md)
- **模板**: [BatchImportPluginTemplate.java](../assets/BatchImportPluginTemplate.java)

---

## 能力类

<a id="view-handler"></a>
### 视图打开与跳转
- **关键词**: 后台打开表单 / 列表 / 新页签跳转
- **入口类**: `ViewHandler` · `AutoCloseViewHandler` · `FormShowParameter`
- **按需参考**: [view-handler.md](../references/adv/view-handler.md)

<a id="form-utils"></a>
### 界面工具
- **关键词**: 表单控件 / UI 消息 / 元数据读取
- **入口类**: `FormUtils` · `this.getView()` / `this.getModel()` · `kd.bos.form.control`
- **按需参考**: [form-utils.md](../references/adv/form-utils.md)
- **原生 SDK**: [plugin-form.md](../references/base/plugin/plugin-form.md) · [plugin-bill.md](../references/base/plugin/plugin-bill.md) · [plugin-list.md](../references/base/plugin/plugin-list.md)
- **片段**: [ViewControlOpsSample](../assets/snippets/form/ViewControlOpsSample.java) · [ConfirmDialogSample](../assets/snippets/form/ConfirmDialogSample.java) · [F7FilterSample](../assets/snippets/form/F7FilterSample.java)

<a id="query"></a>
### 查询与存取
- **关键词**: 数据加载 / 保存 / 查询 / ORM / DataSet
- **入口类**: `QueryServiceHelper` · `QFilter` · `BusinessDataServiceHelper` · `SaveServiceHelper` · `OperationServiceHelper`
- **按需参考**: [实体查询、过滤与单据写入](../references/query-dataset.md) · [项目已有的查询封装](../references/adv/query-dataset.md)
- **原生 SDK**: [sdk-dynamic-model-svc.md](../references/base/sdk/sdk-dynamic-model-svc.md) · [sdk-orm-access.md](../references/base/sdk/sdk-orm-access.md) · [sdk-algo.md](../references/base/sdk/sdk-algo.md)
- **片段**: [BatchQuerySample](../assets/snippets/query/BatchQuerySample.java) · [DataSetQueryStatSample](../assets/snippets/query/DataSetQueryStatSample.java) · [DynamicObjectCrudSample](../assets/snippets/data/DynamicObjectCrudSample.java)

<a id="basedata"></a>
### 基础资料
- **关键词**: 基础资料 / 管控策略 / 分配 / 个性化 / 客户 / 物料 / 供应商
- **入口类**: `BaseDataServiceHelper` · `kd.bd.master.*`
- **字段证据**: 复用当前任务中匹配目标环境的 `refType` / `entityId` 证据；缺失或范围不足时，再用 `cosmic-form-metadata.py` / `cosmic-basedata-query.py` 或 `kingdee-metadata-analyzer` 补证，不重复查询已确认字段
- **原生 SDK**: [sdk-dynamic-model-svc.md](../references/base/sdk/sdk-dynamic-model-svc.md)
- **片段**: [BaseDataQuerySample](../assets/snippets/query/BaseDataQuerySample.java)

<a id="dynamic-object"></a>
### 数据包操作
- **关键词**: DynamicObject / 安全取值 / 序列化
- **入口类**: `DynamicObjectUtils` · `DynamicObject` · `DynamicObjectCollection`
- **按需参考**: [dynamic-object.md](../references/adv/dynamic-object.md)
- **原生 SDK**: [sdk-dynamic-object.md](../references/base/sdk/sdk-dynamic-object.md)
- **片段**: [DynamicObjectOpsSample](../assets/snippets/data/DynamicObjectOpsSample.java) · [DynamicObjectCrudSample](../assets/snippets/data/DynamicObjectCrudSample.java)

<a id="entity-metadata"></a>
### 元数据与结构
- **关键词**: 实体元数据 / 字段路径 / DBRoute
- **入口类**: `EntityUtils` · `EntityType` · `MainEntityType` · `IDataEntityProperty` · `DBRoute`
- **按需参考**: [entity-metadata.md](../references/adv/entity-metadata.md)
- **原生 SDK**: [sdk-entity-model.md](../references/base/sdk/sdk-entity-model.md) · [sdk-orm-access.md](../references/base/sdk/sdk-orm-access.md)

<a id="flex-prop"></a>
### 弹性域
- **关键词**: 弹性域字段 / 值解析
- **入口类**: `FlexPropUtils` · `FlexType`
- **按需参考**: [flex-prop.md](../references/adv/flex-prop.md)

<a id="message"></a>
### 消息通知
- **关键词**: 消息 / 邮件 / 短信 / 企业微信
- **入口类**: `MessageServiceHelper` · `EmailInfo` · `kd.bos.message.api.*`
- **片段**: [MessageNotifySample](../assets/snippets/message/MessageNotifySample.java)

<a id="attachment"></a>
### 附件与文件
- **关键词**: 附件上传 / 下载 / 面板复制 / 面板与字段绑定 / 保存后附件丢失
- **入口类**: 项目已具备时用 `AttachmentUtils`；原生 `AttachmentServiceHelper`
- **按需参考**: [attachment-api.md](../references/adv/attachment-api.md)
- **原生 SDK**: [sdk-file.md](../references/base/sdk/sdk-file.md)
- **片段**: [AttachmentUploadBindSample](../assets/snippets/attachment/AttachmentUploadBindSample.java)

<a id="request-context"></a>
### 上下文判定
- **关键词**: 组织 / 权限 / 上下文
- **入口类**: `RequestContext`
- **按需参考**: [request-context.md](../references/adv/request-context.md)
- **原生 SDK**: [sdk-request-context.md](../references/base/sdk/sdk-request-context.md)

<a id="thread-context"></a>
### 并发上下文恢复
- **关键词**: 跨线程身份 / 上下文恢复 / 线程池批量处理
- **入口类**: `RequestContextUtils` · `ThreadPools` · `ExecutorServiceUtils`
- **按需参考**: [request-context.md](../references/adv/request-context.md)
- **原生 SDK**: [sdk-threadpool.md](../references/base/sdk/sdk-threadpool.md) · [sdk-request-context.md](../references/base/sdk/sdk-request-context.md)
- **片段**: [SampleThreadPoolBatch](../assets/snippets/concurrent/SampleThreadPoolBatch.java)

<a id="distributed-transaction"></a>
### 跨服务事务与资源预占
- **关键词**: 审核预占余额 / 序列资源预占 / 跨库跨服务事务 / KDTX / TCC / 最终一致性
- **先读**: [sdk-tx.md](../references/base/sdk/sdk-tx.md)，先区分本地 TX、最终一致性和 TCC；保留调用方事务边界。
- **入口**: 审核等操作内接入仍配合操作插件；TCC 的静态 `Try` 要在已确认的本地事务内调用。

<a id="mq-consumer"></a>
### 消息队列
- **关键词**: MQ / 消息队列 / 异步消费 / MessageConsumer
- **入口类**: `MessageConsumer` · `MessageAcker` · `MQFactory` · `DLock`
- **片段**: [SampleMQConsumer](../assets/snippets/mq/SampleMQConsumer.java)

<a id="cache"></a>
### 缓存
- **关键词**: 缓存 / AppCache / 分布式缓存 / loadFromCache
- **入口类**: `AppCache` · `DistributeSessionlessCache` · `CacheFactory` · `BusinessDataServiceHelper.loadFromCache`
- **片段**: [SampleCacheUsage](../assets/snippets/cache/SampleCacheUsage.java)

<a id="business-extpoints"></a>
### 业务拓展点查询
- **关键词**: 业务拓展点 / 业务扩展点 / SDK 扩展接口 / 扩展场景 / 扩展插件 / 二开接口 / Java 示例 / route extpoint
- **模块盘点**: 源码清单、绑定审计或治理排序先读 [扩展点盘点与治理](../references/extension-inventory.md)；已有离线材料可直接分析，不因命中本卡片自动查询环境
- **入口脚本**: `scripts/cosmic-extpoints-query.py`
- **在线查询**: 仅在任务需要且目标/范围已授权时，按入口配置规则选择环境并显式传入绝对路径：`python3 <SKILL_ROOT>/scripts/cosmic-extpoints-query.py --config <PROJECT_ROOT>/ok-cosmic.<env>.json get --keyword <业务关键词>`
- **示例查询**: 默认不用 `--full`；只有当需要生成实现代码或查看返回中的 Java/代码示例时，才追加 `--full`
- **生成前核对**: `--full` 返回清晰 Java 示例只能提供接口、`@Override`、参数和返回值候选；先用目标项目依赖或匹配目标版本的 SDK/Javadoc 确认本次签名，再生成实现。已有有效证据足够时不强制调用 `cosmic-api-knowledge.py detail`；仍不足且该查询适用时，可用 `detail <full.class.Name>` 补证，但其返回也须核对产品与版本
- **约束**: 仅用于定位标准产品预留的业务拓展点候选；不要误判为 OpenAPI 控制器、表单插件或操作插件。清晰示例、新版资料或同一大版本的另一补丁均不自动证明目标 API 可用；未知签名只暂停依赖实现，继续独立本地工作

---

<a id="fallback"></a>
## 未命中兜底

如果需求不属于上述任一场景：

1. **需求可拆分**：将需求拆解为多个子任务，分别匹配卡片。常见组合：
   - "保存前校验 + 审核后下推 + 下推后在 BOTP 回写阶段更新来源" → 操作插件 + 转换插件 + 反写插件
   - "列表批量选中 + 弹窗编辑 + 保存" → 列表插件 + 表单插件 + 操作插件
2. **纯后端逻辑（无 UI、无操作链）**：优先命中"查询与存取""基础资料""消息通知""并发上下文恢复"等能力卡片；仍不匹配时，再回到 `references/base/sdk/` 原生 SDK 文档。
3. **用户想找标准产品预留扩展点**：优先命中 [`#business-extpoints`](#business-extpoints)，用业务关键词查候选接口，按该卡片核对目标签名；已有有效依赖证据时不固定追加 `detail`。
4. **仍无法匹配**：结合相关类检索和项目同类实现判断；需要在线 `cosmic-api-knowledge.py search <关键词>` 时遵守当前环境与授权边界。证据足以支持当前已授权目标的最小实现时继续；只有仍缺少必要业务信息，或存在会改变业务行为、交付范围或已批准方案的多个方向时，才向用户确认。公共接口、依赖、文件结构及其他既有明确批准要求仍照常执行。
5. **扩展代码库探索**（需 `ok-cosmic.json` 配置 `extensionRepos`）：
   用当前需求关键词在扩展代码库中搜索相关 Java 实现，
   作为实现参考但仍需遵守 ok-cosmic 规范。
