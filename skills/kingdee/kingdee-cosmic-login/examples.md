# 苍穹控制台会话示例

以下为本地示例地址。替换为目标部署完整路径。密码或现有 Cookie 由任务的私有配置注入当前进程，避免写入命令行、对话或日志。

## CLI 与宿主

从 Skill 根目录运行。按所需模式选一条。支持显式调用 Skill 的宿主可用 `$kingdee-cosmic-login` 指定环境、账号别名和模式，无需在提示中粘贴凭据。

```bash
python cosmic_login.py http://127.0.0.1:8080/ierp
python cosmic_login.py --check http://127.0.0.1:8080/ierp -
python cosmic_login.py http://127.0.0.1:8080/ierp demo -
python cosmic_login.py http://127.0.0.1:8080/ierp demo - 100002
```

若列出 100001 和 100002，只在任务指定第二个中心时使用最后一条。上面的登录命令在缓存缺失或明确失效时读取 `KINGDEE_CLI_PASSWORD`。探测命令只读取 `KINGDEE_CLI_COOKIE`。查看[字段和退出码](reference.md)。

## Python 同进程调用

将本 Skill 目录加入项目的模块搜索路径。仅在目标声明接受页面会话时，把需要的值交给已授权的调用方。示例把密码读取推迟到无法复用时。

```python
import os
from cosmic_login import auto_login, check_session

def with_console(url, username, dc_id, consume):
    result = auto_login(url, username, lambda: os.environ.get("KINGDEE_CLI_PASSWORD"),
                        dc_id, reuse_cli_session=True)
    if not result["success"]:
        raise RuntimeError(result["error"])
    return consume(result["cookie"], result["csrf_token"])

def probe_only(url, cookie, csrf=""):
    return check_session(url, cookie, csrf_token=csrf)
```

`probe_only` 返回 False 时核对网络、响应类型和端点合同。返回 True 也不能据此推断业务操作权限。

## Shell 状态分支

```sh
if python cosmic_login.py http://127.0.0.1:8080/ierp demo - 100002; then
    echo "控制台会话已验证"
else
    echo "未确认控制台会话" >&2
fi
```

在 CI 中按退出码分支，保留脱敏状态即可。不要归档会话目录或用调试回显输出环境变量。
