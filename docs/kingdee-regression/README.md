# 金蝶回归测试

这些用例供维护 `ai-skills` 源仓库时按需选用。真实环境验收按对应业务入口执行。

## 优化版本如何验收

先确定这次要改善的业务结果或代码缺陷。以最近一次验收通过的版本为起点，保留已通过的能力和失败证据。原始版本只用于追溯。没有可比答卷时明确记作未测，不把另一批题的成绩当成提升。

发题前记录版本指纹、原需求、可接受的等效做法、成功与反例、样本范围和预算。用相同模型、工具、环境、权限与初态，让独立会话从原需求做完约定步骤。只比较同题。新题检验适用范围，修订与复测单列。不得为测试增加业务限制。

| 判定顺序 | 可核查的交付条件 |
| --- | --- |
| 业务首答 | 目标为约定题全部首答通过。按原需求核实产物或真实入口，原本通过的场景无回退。失败、超时、缺证仍列在分母内。正确发现故障可通过排查题，不能记作产品通过。 |
| 代码质量 | 按[差异验收](../../skills/kingdee/kingdee-cosmic/rules/post-check.md#差异验收)逐项核对改动与受影响调用方。针对同一缺陷，比较改动前后的复用、可读性、构建和业务边界。多入口共用规则时，从调用处定位修改点，用只差一个条件的反例核实哪个结果应变、哪个应保持。旧问题与新问题分列，扫描零命中不足以通过。 |
| 稳定性与副作用 | 以独立任务和相同条件下的行为为据。一批全对只说明该批结果。查询保留权限与结果，核对转译前后单条上限。涉及导出时分别记实际请求、重发、重复内容和临时残留。无效测试下载不得进入用户浏览器。 |
| 耗时和消耗 | 先验证质量收益。首答和质量都没改善且稳定性未达标时，省时或省 Token 不能放行。逐题列墙钟秒、原始 Token、扣缓存 Token，核同题合计和最差退步。首轮缓存命中量不同时，另列首轮未缓存输入及扣除它后的用量，保留实耗。判断无效读取是否减少时，核对读取范围、回执大小和截断后的补读。允许的增量须与已验证的收益对应。没有约定幅度时给出实际差额，不能自行划定合格线。 |

每轮先限定题数、调用轮次或总预算，单列准备、诊断和复测成本。已有同版结果直接复用。达到预算、同一失败已定位或缺少可比条件时停止追加测试。改一处后只补变化的证据。结论写明通过、未通过或证据不足，未通过和证据不足的候选不替换已验版本。保留可单独撤回的差异。

在仓库根目录按组件运行 Python 用例：

```sh
python3 -B -m unittest discover -s docs/kingdee-regression/kingdee-cosmic
python3 -B -m unittest discover -s docs/kingdee-regression/kingdee-metadata-change
python3 -B -m unittest discover -s docs/kingdee-regression/kingdee-observability
python3 -B -m unittest discover -s docs/kingdee-regression/kingdee-openapi-client
python3 -B -m unittest discover -s docs/kingdee-regression/kingdee-platform
python3 -B -m unittest discover -s docs/kingdee-regression/kingdee-testing
```

苍穹 Java 检查使用 `skills/kingdee/kingdee-cosmic/requirements.txt` 中的依赖。平台用例使用 `skills/kingdee/kingdee-platform/scripts/kingdee_dev/requirements.txt` 中的依赖。KingScript 检查使用仓库 npm 依赖，也可用 `TYPESCRIPT_ROOT` 指向已有 TypeScript 安装。

```sh
node --test docs/kingdee-regression/kingdee-kingscript/check-project.test.mjs
node --test docs/kingdee-regression/kingdee-testing/pc-controls.test.mjs
```

PC 控件用例用无头 Chromium 加载本地模拟表单。已有 Chrome 时可将环境变量 `CHROME_CHANNEL` 设为 `chrome`。这些用例只核页面脚本，不连接业务环境。

[报表 JVM 用例](kingdee-report/ReportTransformsTest.java)使用项目的苍穹 7.0 SDK 与依赖类路径。编译该文件和 `skills/kingdee/kingdee-report/assets/ReportTransforms.java`，用同一类路径和项目 JVM 选项运行 `ReportTransformsTest`。测试内的日志工厂和进程退出只供独立 JVM 使用。

[菜单查询用例](archive/test_menu_lookup.py)有两项预期断言在迁移前即失败，仅留作历史资料。
