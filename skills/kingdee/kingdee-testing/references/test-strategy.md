# Test Strategy

## 按依赖选测试

| 目标 | 执行与核对 |
| --- | --- |
| 纯计算、日期或条件 | 直接跑业务方法，比较期望值。涉及 SDK 类型时保留目标依赖，区分能否脱离平台运行 |
| 表单、操作插件、静态服务 | 从事件或公开方法进入，替代外部依赖，捕获查询入参、写入、失败后的状态。离线执行见[单测](unit-test-generation.md#离线执行) |
| 真实保存、审核、下推、接口与页面 | 按授权执行对应操作，核对实际记录、关联和副作用。只读探测只证明探测结果 |
| 既有用例或重构 | 查未执行断言、吞错、重复实现、失效替身和资源泄漏；按[回归检查](regression-playbook.md)选本次反例 |
| 失败 | 先分清构建、夹具、产品或环境。未进入业务代码时先修前置条件，到达业务断言后再查业务差异。修复后同输入复验 |

## 平台测试依据

- 从需求映射到调用链、分支、断言和证据。元数据复用已核实的实体与事件，按需查 [metadata-driven-testing](metadata-driven-testing.md)。SDK、JDK、目标版本及测试基类以项目实际依赖为准，不强制 `SvcUnitTest*`，不用异版编译证明兼容。可按需核对 `deprecated-api-blacklist.md` 和 `cross-module-allowed.json` 的适用条件。
- 区分临时验证 `task-local` 与正式回归 `formal`。`scripts/create_test_harness.py`、`scripts/collect_runtime_evidence.py` 使用明确输出目录。一次性探测勿混入交付包。
- 不用假断言、自比较、吞异常、未执行断言或按实现倒推的回调证明真实链路。核对独立的事件输入与保存、返回、关闭或刷新结果。目标编译与真实入口证据分别报告。

## Unit Test Rules

- Prefer pure logic tests when platform I/O can be separated from business logic.
- Isolate platform services, request context and metadata-dependent collaborators before initialization. Prefer proven offline fixtures or existing mocks. Exercise the actual business entry and inspect its effects.
- Do not generate tests for getters, setters, `toString`, `equals`, `hashCode`, `main`, Spring configuration, pure delegation methods, or methods with no meaningful branch/output.
- Assertions must inspect real output, side effects, thrown exceptions, or collaborator interactions.
- Static mocks must be closed by try-with-resources or deterministic teardown.
- Avoid `import static org.mockito.Mockito.*` and `import static org.mockito.ArgumentMatchers.*`; import only used methods.
- Trace each changed behavior to an executed assertion. For multi-step or batch coverage use [the checklist](testcase-completeness.md).

## Testability Refactor Checks

先复用已有边界。仅复杂且独立的业务规则需要拆分时才提取；局部条件不为模拟方便新增类。原入口仍须实际调用提取后的逻辑，并通过同一组业务断言。

- If a new BizLogic class is introduced, verify the original Flow method was replaced by a thin shell in the same diff.
- Keep `ResManager.loadKDString` in Flow/plugin layers. BizLogic should return codes or result objects, not localized platform messages.
- Preserve constants and enums. Do not replace `OperationConst.AUDIT` or similar constants with `"audit"` literals.
- Before choosing a common utility from another product line, check `cross-module-allowed.json`; otherwise recommend an equivalent utility from the same product line.
- Before using platform helpers or internal utilities, follow the evidence checks in `deprecated-api-blacklist.md`; a legacy candidate entry alone cannot label an API deprecated or trigger automatic replacement.
- 新增或改动平台调用/测试基类前，确认该 API 在目标实际依赖或适用目标的官方证据中存在；新版本参考卡命中只作候选。mock 的定义不构成目标版本证据，不升级 SDK 来迎合生成的测试。

## Gradle Verification

1. Locate `gradlew` in the project root or an ancestor directory; verify that the resolved SDK/test classpath matches the task's target product/version. A successful build against another version does not establish target compatibility.
2. Prefer module-level test tasks when the module is known.
3. Run targeted tests. Use a full suite only when shared impact, remaining uncertainty, or project requirements warrant it; passing relevant checks completes verification for the current scope.
4. If dependencies are missing, reuse verified project artifacts or another supported test entry. Report any remaining coverage gap.

## 批量补测与变更范围

用户要求按 diff 或一组类补测时，先沿用指定的比较基线、模块和文件范围；未指定基线则从当前任务的改动记录确定，无法归因的工作区改动单独列出，不纳入本轮或覆盖他人文件。

把本轮变更映射为 `业务行为 → 变更分支/受影响调用方 → 已有用例与断言 → 缺口`。已有 Test 类不代表覆盖新增行为，也不能因类名存在就跳过；优先补充现有有意义的用例。根据真实共享影响决定是否扩大回归，范围外覆盖率偏低本身不授权批量改写。

最终报告新增/补充用例、复用的已有证据、未覆盖行为和范围排除理由。测试归属仍按入口的 `task-local` / `formal` 合同处理，不因批量生成自动提交或保留临时测试。
