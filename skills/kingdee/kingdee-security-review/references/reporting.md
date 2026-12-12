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
