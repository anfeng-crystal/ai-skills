---
name: kingdee-cosmic-login
description: "列出苍穹数据中心，复用、建立、验证或恢复控制台 Cookie 和 CSRF 会话。无需重新登录的业务操作、OpenAPI 令牌和 KCS 登录除外。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.0.0"
  tags: "kingdee, cosmic, login, authentication, cookie"
---

# Kingdee Console Login
> Cross-platform Agent Skill: use host-neutral paths and current project commands.

## 触发条件与会话输入

当前会话缺失时可用 `KINGDEE_LEGACY_SESSION_DIR` 指定旧会话目录。沿用原有站点、数据中心和账号校验，通过身份回读后才在新目录保存。显式指定 `KINGDEE_CLI_SESSION_DIR` 时只使用该目录。换机没有可信会话时按授权重新登录。

仅处理控制台页面会话。审阅故障记录时，按每次请求分别写清来源、响应和结论。语言接口的身份线索、控制台认证与业务写入结果分别判断。只按记录中适用的恢复条件给建议。实际操作先核对目标和原身份，区分超时、拒绝访问和认证失效。外部 OpenAPI 增强型 Token 或旧应用令牌交 `kingdee-openapi-client`。API、元数据、测试和业务动作由发起任务按原授权执行，登录成功不证明接口有权调用。

## 登录与检查流程

控制台会话直连内网时默认跳过 HTTPS 证书校验，按实际连接地址判断。需校验时设置 `KINGDEE_TLS_VERIFY=1` 或用 `KINGDEE_CA_FILE` 指定可信 CA。

从本 Skill 根目录运行 [cosmic_login.py](cosmic_login.py)，保留同目录的 [platform_session.py](platform_session.py)。优先用项目已有 Python。缺少 requests 或 RSA 后端时，按脚本声明用 `uv run --no-project --script cosmic_login.py` 加原参数隔离运行。无 uv 时按[依赖说明](README.md)在虚拟环境补齐后复跑。

```bash
python cosmic_login.py --help
python cosmic_login.py <base_url>
python cosmic_login.py --check <base_url> -
python cosmic_login.py <base_url> <user> - <dc_id>
```

- 仅列出数据中心时只传地址。登录可省略唯一数据中心的 ID。多个候选先核对当前任务配置，无法确定时给出候选并请用户选择。
- 检查现有 Cookie 用 `--check` 和进程变量 `KINGDEE_CLI_COOKIE`，不登录或写缓存。`text/json` 须用原 Cookie 复核控制台。`application/json` 沿用兼容检查，仍需核对部署的访客身份规则。False 表示未确认，不能据此重登。
- 登录用 `-` 先复用站点、部署路径、数据中心和账号一致的私有会话，确需登录才读取 `KINGDEE_CLI_PASSWORD`。沿用本次任务的环境与私有配置，包括已授权的生产范围。不得从记忆、历史或无关工程搜凭据。Python 调用需共享会话时显式传 `reuse_cli_session=True`，见[同进程示例](examples.md)。

复用会话和常规登录不加载观测组件。只有平台要求额外验证时才检查[随包观测组件](runtime/kingdee-observability/guide.md)的辅助文件和 `KINGDEE_CAPTCHA_PYTHON`。组件分开安装时，用 `KINGDEE_OBSERVABILITY_SKILL` 指定其根目录。缺件时说明所缺依赖，保留原身份和授权范围，不自动重登、换账号或接管其他设备。

## 失败恢复与输出

实际登录时校验控制台表单、用户、数据中心和 CSRF。缓存不存在或旧缓存无身份绑定时，核实授权后可独立登录一次。已有绑定会话仅在控制台返回 401，或明确失败且错误码为 100 并提示会话缓存丢失时，才可按授权恢复一次并核对原身份。身份冲突、403、重定向、网络或缓存异常先查原因，保留旧缓存。挤下其他设备需要单独授权。表单动作超时或返回异常时先由调用方回读实际状态，不因登录恢复重放写入。

按[接口契约](reference.md)区分依赖、获取数据中心、公钥、登录和会话校验失败。交付环境、模式、脱敏账号与数据中心、是否复用、Cookie/CSRF 可用性和未验证项。会话原值仅在受限缓存及获准的同进程调用中使用。命令记录、CI、日志和错误栈不含密码、认证头或会话值。
