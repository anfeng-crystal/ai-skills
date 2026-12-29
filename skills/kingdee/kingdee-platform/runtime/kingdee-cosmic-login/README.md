# kingdee-cosmic-login

**作者：** AIHR 交付效能部

**注意：仅限内部使用**

本目录提供金蝶云苍穹控制台页面会话。支持数据中心枚举、现有 Cookie 探测、账号登录和控制台身份验证。外部应用令牌交 `kingdee-openapi-client`。版本、端点、身份和字段含义见[接口契约](reference.md)。

## 准备运行环境

保留整个 Skill 目录。登录 CLI、共享会话和 DTS 需要 `cosmic_login.py` 与 `platform_session.py` 在同一目录。普通 Python 调用可将目录加入模块搜索路径。多工程可在授权的项目中引用同一份目录，避免复制旧脚本。部署或覆盖共享目录需已有授权。

复用项目 Python 3.8+ 环境，Windows 可将 `python` 换为 `py -3`。在本目录运行以下命令检查解释器及入口。

```bash
python -c "import requests, Crypto"
python cosmic_login.py --help
```

如果缺包，使用脚本内的依赖声明隔离运行。将帮助参数换成原始任务参数。首次准备完成后同一缓存可离线加载依赖，实际登录仍需连接目标。

```bash
uv run --no-project --script cosmic_login.py --help
uv run --offline --no-project --script cosmic_login.py --help
```

没有 uv 时，在当前任务的虚拟环境安装同一范围。内网仅提供 rsa 时可使用已有的兼容后端，保留 requests。

```bash
python -m pip install "requests>=2.32,<3" "pycryptodome>=3.20,<4"
```

健康检查只需 requests。遇到验证码挑战按[共享会话约定](reference.md)检查配套解释器和工具。常规登录无需启动浏览器。

## 调用与排错

[CLI、Python 和 Shell 示例](examples.md)覆盖单中心、多中心、仅检查和复用。配置由发起任务按目标环境提供，脚本不扫描项目的账号或配置文件。只通过当前进程传入秘密，禁止把 Cookie、密码、CSRF、认证请求或原始响应写入项目、CI 和告警。已授权的生产鉴权和业务写入分别核对范围。

| 现象 | 下一步 |
|---|---|
| 依赖或 RSA 后端不可用 | 检查当前解释器，按上面的隔离方式恢复并复跑 |
| 数据中心列表无效或公钥获取失败 | 核对完整部署地址、网络、服务响应和数据中心，不猜测账号不存在 |
| 登录被拒绝或其他设备在线 | 核对账号类型、状态及目标认证方式。不要自动接管其他设备 |
| 403、重定向或会话检查未确认 | 分别查端点授权、认证类型、网络及部署兼容性。不要反复登录 |
| 缓存权限、身份或并发冲突 | 保留原文件，核对目录、站点、用户及控制台验证。不要删除缓存强行重试 |
| 登录成功但业务请求结果不明 | 由调用方查实际状态。控制台验证不代表业务执行成功 |

## 📜 变更日志

- **v1.0** — 初版：3 步 RSA 加密登录、多数据中心识别、`--check` 探活、KEY=VALUE 输出
- **v1.1** — 新增 `pycryptodome → rsa` 双后端兜底，DER 重构密钥兜底
- **v1.2** — 完善 CSRF Token 三级回退提取策略
- **v1.3** — CLI 改为只输出 Cookie/CSRF 可用性；原值仅由同进程 Python API 返回
