# Cosmic Login API Reference

## 适用边界

会话误判反例、构件依据与验证限制见[云端知识](https://chatgpt.com/space/page_e566b1d00adc81919b565b6ac209ac5a)；离线使用仍遵循下列本地操作合同。

下列端点、RSA 和 CSRF 回退描述的是随附 `cosmic_login.py` 的当前实现，尚未取得覆盖全部苍穹版本的官方页面登录协议合同；使用时以当前任务已有的目标版本/配置及脱敏会话验证为准，不能宣称与所有浏览器登录方式完全一致。

页面 Cookie/CSRF 与外部 OpenAPI 的应用令牌是不同入口。官方 [金蝶AI苍穹OpenAPI调用流程](https://developer.kingdee.com/knowledge/specialDetail/226337046514476288?category=239331354741842688&id=213309216805890816&type=Knowledge&productLineId=29&lang=zh-CN)（更新于 2025-12-19 10:04，V6.0.1 调整认证）要求外部调用通过第三方应用及代理用户取得令牌，并在请求头传递。仅在目标接口明确接受页面会话时复用本模块的 Cookie；OpenAPI 令牌流程见 `kingdee-openapi-client`。

## cosmic_login.py 接口

### 函数

#### `list_datacenters(base_url, timeout=15) -> list`
获取苍穹数据中心列表。返回 `[{"id": "xxx", "name": "开发中心"}, ...]`

#### `login(base_url, username, password, account_id, language="zh_CN", timeout=15, *, session=None) -> dict`
返回以下字段。调用方传入的 session 由调用方关闭。
```python
{
    "success": bool,
    "cookie": str,          # 完整 Cookie 字符串（可直接用于 HTTP Header）
    "csrf_token": str,      # kd-csrf-token 值
    "error": str,           # 失败时的错误信息
    "account_id": str,      # 数据中心 ID
    "user_id": str,         # 用户 ID（如可获取）
}
```

#### `auto_login(base_url, username, password, account_id="", timeout=15, *, reuse_cli_session=False) -> dict`
account_id 留空时检测数据中心。仅有 1 个且标识有效时自动选择，多个时返回候选。默认使用独立登录，不读写共享缓存，成功字段表示获得 Cookie。选择共享流程时 password 还可传无参读取函数，核验缓存后才按需调用。只有经过控制台验证的共享会话才能用于浏览器交接。

#### `check_session(base_url, cookie, csrf_token="", timeout=8) -> bool`
发送 `POST /api/login/getUserLanguage.do` 探测现有 Cookie。要求直接 HTTP 200、JSON 对象、非空 `userId` 且无显式拒绝。只接受以下两种媒体类型，均不跟随重定向。

- `application/json` 沿用单次请求的兼容检查。部分版本允许访客访问该端点，结果仍需结合部署的访客身份规则判断。
- `text/json` 在已核实的 DEV 部署上，即使未提供 Cookie 或 Cookie 已过期，也会返回语言、数据中心和非空 `userId`。此分支要求 Cookie 和 `accountId`，再用原 Cookie 读取一次 `pc_main_console`，核对数据中心、用户、表单、页面和 CSRF。两次请求分别使用传入的超时。语言端点的标识可能是编码后的用户键，不将其与控制台内码直接比较。

HTML、非对象、错误和未确认的响应返回 `False`。探针不登录、不改写缓存，不能单凭 `False` 判定过期或触发重登。

CLI 保留 `SESSION_VALID=True/False`，退出码分别为 `0/1`；原始 Cookie/CSRF 不回显。

### CLI 会话复用

登录 CLI 和苍穹平台 DTS 使用同一份 `platform_session.py`。默认使用当前用户缓存目录下的 `kingdee-dev/sessions`。可用 `KINGDEE_CLI_SESSION_DIR` 指定独立私有目录，相同授权范围内的命令应使用同一目录。浏览器已登录时，支持任务空间的命令可直接在该空间执行，无须导出浏览器 Cookie。站点根路径与 `/ierp` 共用默认部署，其他部署路径、账号、数据中心各自隔离。目录和会话文件分别校验私有权限。密码与 CSRF 不写会话文件。已有缓存如果只有 Cookie 列表，未绑定身份，须独立登录且验证后才能替换。

新会话目录已指定或当前缓存存在时不查旧目录。否则优先用 `KINGDEE_LEGACY_SESSION_DIR`。未指定时，源码安装先查所属仓库的旧缓存，其余情况查用户旧缓存。验证原身份成功后才写入新目录，保留旧文件。

`reuse()` 用 `pc_main_console` 核对用户 ID、数据中心、表单、页面和 CSRF。验证通过后才保存轮换的 Cookie，若已有缓存被其他进程替换则拒绝覆盖。控制台校验 401，或明确失败且同时有 `error_code=100` 和“会话缓存丢失”时，`acquire()` 才把已有会话视为过期。重新登录的用户必须与原绑定一致。有登录响应用户 ID 时还要与控制台核对。403、网络报错和重定向均不能触发重登。普通动作不进入此恢复流程，传输异常后需要先回读业务状态，再重新打开表单。

验证码挑战沿用平台原流程和 `KINGDEE_CAPTCHA_PYTHON` 指定的项目解释器，使用[随包观测组件](runtime/kingdee-observability/guide.md)的辅助文件。其他设备占用时，CLI 不自动挤下已有会话。一次恢复流程可能包含多个平台请求，不能把鉴权重试套到业务动作上。

## CLI 输出

[按模式选择命令](examples.md)。单独传地址时列出 `DATACENTERS_COUNT`、ID 和名称，兼容 `id`、`accountId`、`dcId`。成功退出 0。登录成功输出 `LOGIN_SUCCESS`、`COOKIE_AVAILABLE`、`CSRF_TOKEN_AVAILABLE`、`ACCOUNT_ID`、`USER_ID` 和 `SESSION_REUSED`。登录失败以 `LOGIN_FAILED` 开头并退出 1。探测模式仅输出 `SESSION_VALID`。命令仍兼容已有的密码和 Cookie 位置参数，优先使用 `-`。日志和报告须进一步隐藏账号、用户及数据中心标识。

## RSA 加密细节

密码使用 RSA PKCS1v1.5 加密。
1. 服务端通过 `/auth/getPublicKey.do` 提供 PEM 公钥
2. 客户端用公钥加密明文密码
3. 加密字节经 Base64 编码后传输

优先使用 pycryptodome。导入不可用时才选用 rsa。
- `pycryptodome`（推荐）: `Crypto.Cipher.PKCS1_v1_5`
- `rsa` 库（备选）: `rsa.encrypt()`

## CSRF Token 提取策略

独立登录依次查找以下来源。共享会话以控制台表单的响应头为准。
1. 从 Cookie 键中查找包含 "csrf" 的项
2. 从响应头 `kd-csrf-token` 获取
3. 从 index.html 页面内容正则提取
