# 外发字段契约与真实测试报文

服务流程向外部接口发送字段，或用户要求按字段释义生成测试报文时，使用本卡片。目标是让 DTS 映射、请求 JSON 和字段来源清单共享同一份可验证契约。

## 证据优先级

按以下顺序确定当前契约；高优先级证据变化时，低优先级产物立即失效：

1. 用户当前明确纠正和最新外部字段说明、接口 schema 或数据字典。
2. 目标接口的可验证类型/错误响应和当前环境元数据。
3. 当前 DTS 中已有映射。
4. 历史测试报文或旧说明，只能作对照。

不要从英文字段名猜编码体系，也不要把“组织字段”“基础资料字段”统一处理。逐字段记录：目标 key、JSON 类型、语义表示、精确编码体系、源字段/关联资料、缺值策略和证据来源。例如 `unified_identity_code` 与 `administrative_org_number` 都属于字符串编码，但不能互换；省市名称可能是文本，而其它地域字段可能要求编码。

## 事件与回写

- 按方向核对授权、触发入口、事件、方案挂载和恢复条件。分清触发记录、实际发送对象、分支及回写字段。只查原因时不重放事件。
- 要求整单发送时只取受影响档案及完整明细。目标缺基础资料时，对照接收字段类型和实际报文。编码和名称按文本传递时检查前导零、完整名称和落库值。
- 反向只写约定字段，核对是否回触。将业务键、方向、动作、原实例、映射预期和允许变化的字段交给数据核对。连接成功只说明可达，受理或实例号仅能定位请求。业务成功要有原实例终态和实际目标值。
- 流程消息投递与交接材料送达分别取证。叫停后只用已有证据交接条件原文、实际结果和未核项。

## 同步工作流

1. 从最新字段说明生成 contract，先确认字段全集、大小写、必填项、JSON 类型和 `semantic_type`。
2. 对照当前 DTS，列出 missing、extra、类型不符、语义来源不符和空值策略不符；用户要求修复时，同步修改 DTS，不得只修测试 JSON。
3. 生成 payload 后为每个字段记录 provenance。用户要求真实生产数据时，只允许：
   - `production_record`：目标生产业务记录的真实值；
   - `production_master_data`：从已验证关联基础资料取得的真实值；
   - `verified_constant`：只有 contract 明确声明固定常量时使用。
4. 源记录缺值或关联不清时，报告缺口并停止该字段；不能为了“无空值”编造 UUID、编码、名称、地址、日期或枚举值。
5. 字段语义、类型、来源或编码体系发生变化时，旧 payload 和旧 DTS 映射都标为 stale，重新生成并复核，不能沿用旧值。
6. 运行确定性校验；静态通过只证明字段、类型、语义标签和来源清单一致，不等于接口已调用或目标系统已接受。

## 全量修复门禁

- 用户提供历史成功 payload 时，先把它与最新字段说明、当前错误响应和当前元数据合并成一份带版本/哈希的合同快照；当前用户纠正优先，历史成功 payload 只作为其未覆盖部分的类型与形态证据。
- 在修改 DTS 前，对所有目标主出站流程一次性完成 key、JSON 类型、语义表示、编码体系、空值策略和来源的全量 diff。只有全量 diff 证明其余字段一致时，才可把修复收敛到单个字段。
- 任一多选基础资料、复选框、枚举、数值或日期出现类型错误时，必须扫描两个目标主出站流程中所有同元数据类型字段；不能只修报错栈中首先出现的字段。
- 多选源映射到单选目标时，合同必须明确选取顺序、空值和多余项去向；未明确时停止，不擅自取第一项、拼接或改数组。
- 路由/落表判别字段与业务状态字段分别取证。即使当前编码碰巧相同，也不能复用同一变量；只有合同明确同源时才能复用。
- 每次用户纠正字段形态或业务语义后，旧合同快照和基于它生成的候选 DTS 立即失效，按最新口径重新全量对账。

## 校验文件格式

`contract.json`：

```json
{
  "version": 1,
  "allow_extra": false,
  "fields": {
    "TrackingUnit": {
      "required": true,
      "json_type": "string",
      "semantic_type": "unified_identity_code",
      "source_policy": "real"
    },
    "Province": {
      "required": true,
      "json_type": "string",
      "semantic_type": "text",
      "source_policy": "real"
    }
  }
}
```

`provenance.json`：

```json
{
  "fields": {
    "TrackingUnit": {
      "kind": "production_master_data",
      "semantic_type": "unified_identity_code",
      "source": "verified organization relation"
    },
    "Province": {
      "kind": "production_record",
      "semantic_type": "text",
      "source": "target business record"
    }
  }
}
```

执行：

```text
python3 scripts/validate_outbound_contract.py \
  --contract contract.json \
  --payload payload.json \
  --provenance provenance.json \
  --require-real-provenance
```

退出码 `0` 表示一致；`1` 表示 contract、payload 或 provenance 不一致；`2` 表示输入文件/格式错误。输出只列字段和错误码，不回显业务值。
