# 字段证据分层

继承差量与设计候选的详细依据见[云端知识](https://chatgpt.com/space/page_39a9515828b88191a49edd3efba88b2a)；本文保留离线执行所需的证据规则。

## 目标

字段结论必须区分实体字段、页面控件、物理列、分录层级和代码读写位置，避免把一个层级的证据外推到另一个层级。

## 证据层级

| 层级 | 说明 | 常见来源 |
|---|---|---|
| 实体字段 | `fieldKey`、字段名称、字段类型、引用实体 | `t_meta_entitydesign.fdata`、quick query 字段输出 |
| 页面控件 | 字段是否出现在 PC/移动页面、控件位置、可见/只读状态 | `t_meta_formdesign.fdata`、全景 analyzer |
| 分录层级 | 字段属于单据头、分录、子分录或派生页面 | entity XML 层级、字段父节点 |
| 物理列 | 数据库列名、表名、是否持久化 | 实体设计、表结构、平台字段映射 |
| 代码读写 | 插件中读取、写入、过滤或保存字段的位置 | 源码、反编译结果、扫描报告 |

## 判断规则

- `fieldKey` 证明实体字段存在。再以基础表单控件 `FieldId`、派生布局 `oid` 和父容器链核对有效绑定。布局上的同名标题、列表列或独立控件不能证明实体已加字段。设计器可维护性与业务可编辑性分别取证。
- 区分属性省略、显式空值和 `action="reset"`。新增节点省略属性查同版默认值，继承编辑还须追溯父值。保存后显式值消失时，核对同版序列化与运行回读，再判定含义是否改变。
- 设计期扩展/继承文件记录差量，运行期效果由父元数据与差量叠加；单份差量缺字段不是不存在证据。否定字段存在前，核对目标对象的完整有效链或运行期元数据。扩展通常沿用原实体入口和标识，继承实体有独立标识/入口，不能仅凭共表把两者合并。依据：[扩展继承开发指南](https://vip.kingdee.com/knowledge/specialDetail/218022218066869248?category=475350052731486720&id=312528078846930944&type=Knowledge&productLineId=29&lang=zh-CN)，官方知识正文更新于 2026-07-30，未标最低产品版本；具体链以目标环境为准。
- 单据体字段不能按单据头字段方式读取；必须标注 `entryKey` 或写“未确认”。
- 未拿到物理列证据时，`physicalColumn` 写 `null`，不要由字段标识推断列名。
- 字段类型使用元数据原始类型；未知 `*Field` 保留原始标签，不按白名单排除。
- 代码扫描发现字段读写时，要区分读取、写入、查询过滤、保存提交和 UI 控件赋值。

- 基础资料按实际 `BaseEntityId/BillEntityId` 核对引用与转换，区分本地主键、业务编码、映射字段和外部接口值；同名或单条样本不证明全量等价。
- 页面当前选中值不证明存储值、默认值或选项全集，需核字段与选项定义。
- 截图/表格先逐行枚举并核对总数和主键；裁切、合并单元格或备注含义不明时标未确认。

## JSON 字段格式

```json
{
  "fieldKey": "field_key",
  "name": "字段名",
  "fieldType": "TextField",
  "entryKey": null,
  "physicalColumn": null,
  "evidence": ["entitydesign", "formdesign", "source"]
}
```

## 降级输出

证据不足时不要给确定结论，按以下方式输出：

- 字段存在但页面位置未知：`evidence=["entitydesign"]`，说明页面挂载未确认。
- 页面有控件但物理列未知：`physicalColumn=null`。
- quick query 有警告或截断：把字段列为摸底结果，并建议全景分析或直接读取设计 XML。
- `--fields` 缓存的 `fieldEvidence.scope=design-layer-candidates` 表示各层原始候选；`chainComplete` 仅说明已遍历 XML 声明的父引用，不覆盖外部扩展或运行期合并。`effectiveFieldsResolved=false` 不得提升为有效全集。`unresolvedDeltas` 保留 `action/oid` 和来源层，含无 Key 节点；不据此猜测最终字段。当前最多读取 32 个祖先，循环、上限、缺失/无效 XML、只声明 InheritPath 而无可解析父引用均记录缺口。
