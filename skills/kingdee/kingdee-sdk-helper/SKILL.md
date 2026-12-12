---
name: kingdee-sdk-helper
description: "定位金蝶云苍穹 Java SDK 类、方法重载和 Javadoc，核对目标项目的签名与版本兼容性。报表 Algo/DataSet 专项用 kingdee-report，单据字段和插件挂载用 kingdee-metadata-analyzer。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.2.0"
  tags: "kingdee, cosmic, SDK, API, Javadoc"
---

# Kingdee SDK Reference

> Cross-platform Agent Skill · 用索引定位声明，用目标实际依赖核对可用性。

## 触发与路由

查苍穹 Java API、同名类、继承方法或版本差异时使用。纯查询不依赖项目。业务插件实现交 `kingdee-cosmic`，报表 Algo/DataSet 签名交 `kingdee-report`。通用 Java 或只需解释已有代码时无需检索。

## 输入与查询流程

复用已有证据。需要索引时，从本 Skill 目录用可用的 Python 3 执行 `scripts/sdk_search.py`，不把大型索引全文读入上下文。以下命令分别查指定类的所有同名重载、查声明者和消除同名类歧义。

```bash
python3 scripts/sdk_search.py "OperationServiceHelper#executeOperate" --target-version 7.0
python3 scripts/sdk_search.py "#getCurrUserId"
python3 scripts/sdk_search.py "kd.bos.algox.Collector#collect"
```

- 支持类名、全限定名、关键词和 `类名.方法名`。方法名区分大小写。类名与方法名冲突时，用带引号的 `"#方法名"`。候选有多个时按包、用途和项目引用选择，仍影响结论才询问。
- 已有目标索引可传 `--sdk-path` 和实际路径。含空格路径按当前宿主引用。`--target-version` 只比较版本，不切换索引。保留 `7.0` 的原粒度，不能从索引或 JAR 文件名补出补丁号。

## 核验与失败处理

- 本类未列出方法时，沿有依据的父类和接口查声明、可见性、静态或实例、参数顺序、返回和异常。核对同类型参数含义、事件时机及回调映射时读[证据来源与核验方法](references/evidence-source-routing.md)。缺参数名不猜含义，参数改名不构成重载。
- 未命中或索引读取失败时，先核对拼写、路径、解释器与索引结构，再查目标解析出的依赖、同版本 Javadoc 或源码。区分 Java 废弃、脚本废弃、内部接口与未收录。不要为消除冲突切换项目依赖或额外登录。
- 版本冲突先查实际类路径。目标依赖已能证明本次签名时，未知补丁不阻塞独立核验。失败只报脱敏类别与可用替代来源。

## 输出

用简体中文给出声明类全名、完整重载、必要语义、来源与目标版本，分别说明签名、行为、编译和运行的证据与缺口。单条索引命中、同版文本、项目片段或 mock 不能单独证明目标可用。仅在用户要求且接口与所需元数据已核实后给最小示例，未确认部分保留为候选。
