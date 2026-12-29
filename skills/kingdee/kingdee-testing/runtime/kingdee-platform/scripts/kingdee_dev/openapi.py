"""Read form metadata using the configured OpenAPI application."""
from urllib.parse import urlsplit
import json
import os
import re

import environment
from kingdee_tls import business_session, flag
from database import route_database, cursor, platform_settings, site_origin


class AccessTokenExpired(ValueError):
    pass


def inspect_api(path, *, registration=False):
    if not re.fullmatch(r"/v[12]/[A-Za-z0-9_./-]{1,240}", path) or ".." in path.split("/"):
        raise ValueError("请输入平台 API 管理中的完整路由，如 /v2/应用/接口")
    # Some older installations expose only the base definition. Require the extra
    # registration tables only when the caller needs their independent evidence.
    fields = joins = ""
    if registration:
        fields = """, trim(s.fmethodname) AS handler_method,
                    trim(c.fnumber) AS custom_sort_code, trim(g.fnumber) AS group_code,
                    cast(s.fcustomsort AS text) AS custom_sort_id, cast(s.fgroup AS text) AS group_id"""
        joins = """
            LEFT JOIN public.t_openapi_custom_sort c ON c.fid = s.fcustomsort
            LEFT JOIN public.t_open_customgroup g ON g.fid = s.fgroup"""
    # An explicitly configured sys must pass its own validation, even when eip exists.
    routes = environment.profile().get("dbRoutes", {})
    route = "eip" if "eip" in routes and "sys" not in routes else "sys"
    with cursor(route_database(route)) as query:
        query.execute(f"""
            SELECT trim(s.fnumber) AS code, trim(s.furlformat) AS route, trim(s.fhttpmethod) AS method,
                   s.fstatus AS status, s.fenable AS enabled, s.fapiservicetype AS development_mode,
                   s.fisasync AS asynchronous, s.foperation AS operation, s.fbizobject AS business_object
                   {fields}
            FROM public.t_open_apiservice s
            {joins}
            WHERE s.furlformat = %s LIMIT 2
        """, (path,))
        rows = query.fetchall()
    if len(rows) != 1:
        raise ValueError("API 完整路由没有唯一匹配")
    definition = dict(rows[0])
    definition["method_name"] = {"0": "GET", "1": "POST", "9": "ALL"}.get(definition["method"])
    definition["http_method"] = definition["method_name"]  # Keep the original HTTP alias for callers.
    definition["development_mode_name"] = {
        "0": "零代码配置", "1": "AI", "2": "Java插件", "3": "脚本开发", "4": "Servlet开发",
    }.get(definition["development_mode"])
    return definition


def check_api_configuration(args):
    expected = {"handler_method": args.expect_handler, "custom_sort_code": args.expect_custom_sort}
    expected = {key: value.strip() for key, value in expected.items() if value is not None}
    if any(not value for value in expected.values()):
        raise ValueError("登记方法名和自定义分类的预期值不能为空")
    definition = inspect_api(args.path, registration=args.registration or bool(expected))
    mismatches = [key for key, value in expected.items() if definition[key] != value]
    print(json.dumps({"step": "openapi-definition-readback", "environment": args.env, **definition}, ensure_ascii=False), flush=True)
    if mismatches:
        raise ValueError("OpenAPI 登记不符合预期：" + ", ".join(mismatches))
    return 0


def get_meta_fields(form):
    import requests
    from dotenv import dotenv_values

    config, origin, account = platform_settings()
    metadata = config["meta"]
    auth = metadata["auth"]
    if auth.get("type") != "access_token":
        raise ValueError("当前 OpenAPI 命令适用已验证的 access_token 配置")
    file = environment.PROJECT_ROOT / ".env"
    local_values = dotenv_values(file, interpolate=False) if file.is_file() else {}

    def configured_secret(key):
        name = environment.secret_env_name(auth[key], key)
        value = os.environ.get(name) or local_values.get(name)
        if not value:
            raise ValueError(f"未配置 OpenAPI 环境变量 {name}")
        return value

    with business_session(requests.Session(), flag(metadata.get("skipSslVerify"))) as client:
        def call(url, body, label, headers=None, *, allow_expired_token=False):
            parsed = urlsplit(url)
            if site_origin(url) != origin or not parsed.path.startswith("/ierp/"):
                raise ValueError("OpenAPI 请求地址与所选环境的配置不一致")
            try:
                response = client.post(url, json=body, headers=headers, timeout=15, allow_redirects=False)
                if allow_expired_token and response.status_code == 401:
                    raise AccessTokenExpired("OpenAPI 访问令牌已失效")
                payload = response.json()
            except AccessTokenExpired:
                raise
            except (requests.RequestException, ValueError):
                raise ValueError(f"{label} 未返回可验证的 平台 JSON 响应") from None
            if not isinstance(payload, dict):
                raise ValueError(f"{label} 返回了非预期的 平台 JSON 结构")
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
            }, "获取 应用令牌").get("app_token")
            if not app_token:
                raise ValueError("平台未返回应用令牌")
            access = call(auth["loginUrl"], {
                **standard, "apptoken": app_token, "user": configured_secret("usernameEnv"), "usertype": auth["usertype"],
            }, "获取 访问令牌").get("access_token")
            if not access:
                raise ValueError("平台未返回访问令牌")
            return access

        def read_fields(access, *, allow_expired_token=False):
            return call(metadata["endpoints"]["getMetaFields"], {
                "data": {"formId": form, "entityNumber": form},
            }, "获取业务对象字段", {"access_token": access}, allow_expired_token=allow_expired_token)

        existing = os.environ.get(environment.secret_env_name(auth.get("accessTokenEnv") or None, "OPENAPI_ACCESS_TOKEN"))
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
