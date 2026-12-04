"""Read form metadata using the configured DEV OpenAPI application."""
from urllib.parse import urlsplit
from environment import PROJECT_ROOT
import json
import os
import re

from database import route_database, cursor, dev_settings


class AccessTokenExpired(ValueError):
    pass


def inspect_api(path):
    if not re.fullmatch(r"/v[12]/[A-Za-z0-9_./-]{1,240}", path) or ".." in path.split("/"):
        raise ValueError("请输入平台 API 管理中的完整路由，如 /v2/应用/接口")
    with cursor(route_database("sys")) as query:
        query.execute("""
            SELECT trim(fnumber) AS code, trim(furlformat) AS route, trim(fhttpmethod) AS method,
                   fstatus AS status, fenable AS enabled, fapiservicetype AS development_mode,
                   fisasync AS asynchronous, foperation AS operation, fbizobject AS business_object
            FROM public.t_open_apiservice
            WHERE furlformat = %s LIMIT 2
        """, (path,))
        rows = query.fetchall()
    if len(rows) != 1:
        raise ValueError("DEV API 完整路由没有唯一匹配")
    definition = dict(rows[0])
    definition["method_name"] = {"0": "GET", "1": "POST", "9": "ALL"}.get(definition["method"])
    definition["development_mode_name"] = {
        "0": "零代码配置", "1": "AI", "2": "Java插件", "3": "脚本开发", "4": "Servlet开发",
    }.get(definition["development_mode"])
    return definition


def check_api_configuration(args):
    print(json.dumps({"step": "openapi-definition-readback", **inspect_api(args.path)}, ensure_ascii=False), flush=True)
    return 0


def get_meta_fields(form):
    import requests
    from dotenv import dotenv_values

    config, origin, account = dev_settings()
    metadata = config["meta"]
    auth = metadata["auth"]
    if auth.get("type") != "access_token":
        raise ValueError("当前 DEV OpenAPI 命令适用已验证的 access_token 配置")
    file = PROJECT_ROOT / ".env"
    local_values = dotenv_values(file) if file.is_file() else {}

    def configured_secret(key):
        name = auth[key]
        value = os.environ.get(name) or local_values.get(name)
        if not value:
            raise ValueError(f"未配置 DEV OpenAPI 环境变量 {name}")
        return value

    with requests.Session() as client:
        def call(url, body, label, headers=None, *, allow_expired_token=False):
            parsed = urlsplit(url)
            if f"{parsed.scheme}://{parsed.netloc}" != origin or not parsed.path.startswith("/ierp/"):
                raise ValueError("OpenAPI 请求地址与已核实的 DEV 配置不一致")
            try:
                response = client.post(url, json=body, headers=headers, timeout=15, allow_redirects=False)
                if allow_expired_token and response.status_code == 401:
                    raise AccessTokenExpired("DEV OpenAPI 访问令牌已失效")
                payload = response.json()
            except AccessTokenExpired:
                raise
            except (requests.RequestException, ValueError):
                raise ValueError(f"{label} 未返回可验证的 DEV JSON 响应") from None
            if not isinstance(payload, dict):
                raise ValueError(f"{label} 返回了非预期的 DEV JSON 结构")
            code = payload.get("errorCode", payload.get("code"))
            if not response.ok or payload.get("status") is not True:
                safe_code = code if str(code).isalnum() else None
                raise ValueError(f"{label} 失败，HTTP {response.status_code}，平台码 {safe_code}")
            result = payload.get("data")
            if not isinstance(result, dict):
                raise ValueError(f"{label} 缺少平台数据对象")
            return result

        def acquire_token():
            standard = {"accountId": account, "tenantid": auth["tenantid"], "language": "zh_CN"}
            app_token = call(auth["appTokenUrl"], {
                **standard, "appId": auth["appId"], "appSecuret": configured_secret("appSecretEnv"),
            }, "获取 DEV 应用令牌").get("app_token")
            if not app_token:
                raise ValueError("DEV 未返回应用令牌")
            access = call(auth["loginUrl"], {
                **standard, "apptoken": app_token, "user": configured_secret("usernameEnv"), "usertype": auth["usertype"],
            }, "获取 DEV 访问令牌").get("access_token")
            if not access:
                raise ValueError("DEV 未返回访问令牌")
            return access

        def read_fields(access, *, allow_expired_token=False):
            return call(metadata["endpoints"]["getMetaFields"], {
                "data": {"formId": form, "entityNumber": form},
            }, "获取业务对象字段", {"access_token": access}, allow_expired_token=allow_expired_token)

        existing = os.environ.get(auth.get("accessTokenEnv") or "KINGDEE_DEV_OPENAPI_ACCESS_TOKEN")
        if existing:
            try:
                fields = read_fields(existing, allow_expired_token=True)
            except AccessTokenExpired:
                fields = read_fields(acquire_token())
        else:
            fields = read_fields(acquire_token())
    entity_fields = fields.get("entityFields")
    business_object = fields.get("form")
    if (str(fields.get("code")) != "200" or not isinstance(entity_fields, list) or not entity_fields
            or not isinstance(business_object, dict) or business_object.get("formId") != form):
        raise ValueError("OpenAPI 未返回指定业务对象的元数据")
    return {"form": form, "entityFields": len(entity_fields), "traceId": fields.get("traceId")}
