# Regression Playbook

按差异选反例。用同一入口、输入和断言对照修复前后。原版本不可执行时，使用受控错误输入或故障替身，确认失败落在预期业务断言。未执行、仅编译、夹具初始化报错均不能证明回归有效。

## RC-2605-01 - 重构后的入口

仅在实际拆出业务逻辑时，验证原回调调用新逻辑且只执行一次。原有处理仍执行、分支未接入或失败后重复写入均应修复。无需为测试新增分层。

## RC-2605-02 - 消息与业务规则

已有展示层和独立业务层时，保留消息本地化边界。纯逻辑不得为生成提示引入对平台运行环境的依赖。

## RC-2605-03 - Illegal cross-product utility import

Trigger when code from one product line imports utility classes from another product line and the pair is not allowed by `cross-module-allowed.json`.

Expected warning:

```text
[P3 告警] 跨产品线依赖
```

## RC-2605-04 - Operation-code string literal drift

Trigger when code replaces operation constants or enums with literals such as `"audit"`, `"unaudit"`, `"submit"`, or `"unsubmit"` around code fields like `operateKey`, `billStatus`, `billType`, `status`, or `type`.

Expected block:

```text
[阻断] 操作码字面值检测命中
```

## RC-2605-05 - Pure delegation extracted as BizLogic

Trigger when a method with no business branch and only a one-line helper delegation is extracted into a BizLogic wrapper or receives a low-value test.

Expected block:

```text
[阻断] 过度工程化
```

## RC-2605-06 - Deprecated platform API

Trigger only when the target SDK annotation/Javadoc or an applicable official migration notice confirms that the exact called overload is deprecated. A legacy candidate entry in `deprecated-api-blacklist.md` triggers source lookup, not this finding.

Expected warning:

```text
[已确认废弃] <类与完整重载>：<目标版本与官方/SDK证据>；按项目规则处置
```

## RC-2605-07 - Mockito wildcard import or fake assertion

Trigger when tests contain wildcard Mockito imports, `assertTrue(true)`, or self-comparison assertions.

Expected block:

```text
[阻断] 测试代码质量门控失败
```

## Maintenance

- Append new cases instead of deleting existing ones.
- Each case should include example code, trigger rule, and expected output.
- After a major rule update, replay all cases against the current guidance.
