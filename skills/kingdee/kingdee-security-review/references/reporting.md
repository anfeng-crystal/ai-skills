# 本地审查报告

从 Skill 根运行 `python3 scripts/report_writer.py --help`。将已审阅的材料整理成 UTF-8 JSON 对象。以下示例可保存为 `findings.json` 后运行入口命令。

```json
{
  "title": "接口权限审查",
  "mode": "audit",
  "scope": "local",
  "target": "local-service",
  "findings": [
    {
      "id": "F-01",
      "severity": "Low",
      "title": "入口点未确认",
      "target": "local-service",
      "verification": "source-only candidate",
      "evidenceSummary": "Review.java:27 有处理方法，缺目标版本的挂载与过滤链证据。",
      "recommendation": "核对同版本注册记录、业务用户和组织权限。"
    }
  ]
}
```

- `findings` 用对象数组，无发现时显式传 `[]`。按 Critical、High、Medium、Low、Info 排序。同一报告内重复目标使用同一代号，代号不跨报告关联。
- `verification` 缺省为 `unverified`。脚本不判断证据真假或自动升级状态。报告中的静态、只读和运行结论由审阅者按证据确认。
- `evidenceSummary` 使用单行、已脱敏的事实与相对源码位置。旧 `evidence` 仅兼容 `Review.java:27`、`src/Review.java:27:3` 等位置。原始消息、结构化对象和多行内容会被遮蔽。不要把原文改名后放入摘要。
- 脚本会遮蔽常见敏感字段、HTTP 地址及已知目标名称，无法识别所有未标记的秘密或上下文身份。写入前核对所有字段和路径，写入后检查终端和最终 Markdown。需要补充证据时，先将其整理为脱敏摘要。
- 输入和输出使用不同文件。显式指定已有输出会整体替换该报告，先核对目的地。退出码 0 表示渲染成功，参数、格式和路径错误返回 2。报告生成不会验证业务系统或提交任何内容。

## 核对报告范围

有已确认的审阅范围清单时，先运行 `python3 scripts/review_scope.py --input findings.json --scope review.json`。两个文件均使用脱敏代号。只核对已有记录，不访问服务、不核发授权。

```json
{"records":[{"target":"local-service"}]}
```

每行必须给出 `target`。还可按组织、主体、动作加入 `organization`、`subject`、`action`。所有范围行使用同一组字段，不允许空值或通配符。报告逐条优先使用 finding 自己的值，字段省略时继承报告顶层值。显式为空按缺证据处理。按整行匹配，不跨组织拼接不同授权。

匹配返回 0。需复核返回 1，`missingRows` 和 `outsideRows` 分别列出信息不足和超出范围的序号，从 1 开始。输入无效返回 2。空发现列表只说明没有待核对的记录。保留存在问题的原始发现，勿据此删除或压低等级。
