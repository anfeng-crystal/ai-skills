#!/usr/bin/env python3
"""Verify Cosmic enhanced authentication and optional read-only queries without logging credentials."""
import argparse
from datetime import datetime
import http.client
import json
import os
from pathlib import Path
import secrets
import socket
import ssl
import stat
import sys
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from check_response import InvalidResponse, check_response, invalid_constant, unique_fields
from query_check import check_catalog, check_query, prepare_catalog, prepare_query


class AuthError(ValueError):
    """Only fixed reason codes may be returned to the caller."""


class ArgumentParser(argparse.ArgumentParser):
    """Redact invalid command-line values at both parser levels."""

    def error(self, message):
        # argparse diagnostics normally repeat unknown arguments, which may contain secrets.
        self.exit(2, '{"status": "fail", "reason": "invalid_arguments"}\n')


def read_config(path):
    try:
        with Path(path).expanduser().open("rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or (os.name == "posix" and info.st_mode & 0o077):
                raise AuthError("config_not_private")
            raw = stream.read(65537)
        if len(raw) > 65536:
            raise AuthError("config_too_large")
        config = json.loads(raw, object_pairs_hook=unique_fields, parse_constant=invalid_constant)
    except AuthError:
        raise
    except (OSError, RuntimeError, ValueError):
        raise AuthError("invalid_config") from None
    if not isinstance(config, dict):
        raise AuthError("invalid_config")
    for key in ("base_url", "client_id", "client_secret", "username", "accountId"):
        value = config.get(key)
        if not isinstance(value, str) or not value.strip():
            raise AuthError("invalid_" + key)
    address = config["base_url"]
    try:
        site = urlsplit(address)
        port = site.port
    except ValueError:
        raise AuthError("invalid_base_url") from None
    if (site.scheme not in ("https", "http") or not site.hostname or site.username is not None
            or port == 0 or any(c in address for c in "?#\\") or not address.isascii()
            or any(not c.isprintable() or c.isspace() for c in address)
            or "%" in address or "//" in site.path or {".", "..", "kapi"} & set(site.path.lower().split("/"))):
        raise AuthError("invalid_base_url")
    return config, site


def request(site, method, route, body, headers, *, timeout, insecure):
    # Direct requests only. Never forward credentials to a proxy or redirect target.
    if site.scheme == "https":
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        if insecure:
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
        else:
            context.load_default_certs()
        connection = http.client.HTTPSConnection(site.hostname, site.port, timeout=timeout, context=context)
    else:
        connection = http.client.HTTPConnection(site.hostname, site.port, timeout=timeout)
    path = site.path.rstrip("/") + "/kapi" + route
    try:
        connection.request(method, path, body, {"Content-Type": "application/json", "Accept": "application/json", **headers})
        with connection.getresponse() as response:
            body = response.read(1024 * 1024 + 1)
            if len(body) > 1024 * 1024:
                raise AuthError("response_too_large")
            return response.status, body
    finally:
        connection.close()


def post(site, endpoint, payload, *, timeout, insecure):
    return request(site, "POST", "/oauth2/" + endpoint, json.dumps(payload).encode("utf-8"), {},
                   timeout=timeout, insecure=insecure)


def known_error_code(body):
    """Do not display arbitrary server strings, including a reflected client secret."""
    try:
        reply = json.loads(body, object_pairs_hook=unique_fields, parse_constant=invalid_constant)
        code = reply.get("errorCode") if isinstance(reply, dict) else None
        if type(code) in (str, int) and str(code) in ("400", "401", "403", "429", "500", "603", "612"):
            return str(code)
    except (ValueError, RecursionError):
        pass
    return None


def verify_query(site, token, args, query, report):
    catalog = args.command == "catalog-check"
    if catalog:
        method, route, payload = "POST", args.path, json.dumps(query).encode("utf-8")
    else:
        route, params, expected = query
        method, payload = "GET", None
    result = report["catalog" if catalog else "query"] = {"status": "fail", "method": method}
    if not token.isascii() or not token.isprintable():
        raise InvalidResponse("invalid_token_header")
    status, body = request(site, method, route, payload, {args.token_header: token},
                           timeout=args.timeout, insecure=args.insecure)
    result["http_status"] = status
    try:
        if catalog:
            check_catalog(body, args, query, result)
        else:
            check_query(body, args, params, expected, result)
    except InvalidResponse:
        code = known_error_code(body)
        if code is not None:
            result["error_code"] = code
        raise


def auth_check(args):
    report = {"status": "fail", "token_kind": "access_token"}

    def exchange(endpoint, **fields):
        step = report[endpoint] = {"status": "fail"}
        fields.update(client_id=config["client_id"], accountId=config["accountId"],
                      nonce=secrets.token_hex(16), timestamp=datetime.now(zone).strftime("%Y-%m-%d %H:%M:%S"))
        status, body = post(site, endpoint, fields, timeout=args.timeout, insecure=args.insecure)
        step["http_status"] = status
        try:
            checked = check_response(body, endpoint=endpoint, http_status=status, token_kind="access_token")
        except InvalidResponse:
            code = known_error_code(body)
            if code is not None:
                step["error_code"] = code
            raise
        # Only extract credentials after checking HTTP, duplicate keys, status and data types.
        response = json.loads(body)
        step.update(status=checked["status"], remaining_ms=checked["remaining_ms"],
                    error_code=str(response["errorCode"]))
        return response["data"]

    try:
        config, site = read_config(args.config)
        command = getattr(args, "command", None)
        query = None
        if command == "query-check":
            query = prepare_query(args, sys.stdin.buffer)
        elif command == "catalog-check":
            query = prepare_catalog(args)
        try:
            zone = ZoneInfo(args.timezone)
        except (ZoneInfoNotFoundError, ValueError, OSError):
            raise AuthError("invalid_timezone") from None
        issued = exchange("getToken", client_secret=config["client_secret"], username=config["username"])
        verified = exchange("verifyToken", token_type_hint="access_token", token=issued["access_token"])
        report["verifyToken"]["active"] = verified["active"]
        if query is not None:
            verify_query(site, issued["access_token"], args, query, report)
        report["status"] = "pass"
    except (AuthError, InvalidResponse) as error:
        report["reason"] = str(error)
    except ssl.SSLCertVerificationError:
        report["reason"] = "certificate_error"
    except (socket.timeout, TimeoutError):
        report["reason"] = "timeout"
    except (OSError, http.client.HTTPException, UnicodeError):
        report["reason"] = "connection_error"
    return report


def main(argv=None):
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    auth = commands.add_parser("auth-check", help="Obtain and verify an access token", allow_abbrev=False)
    query = commands.add_parser("query-check", allow_abbrev=False,
                                help="Verify one authorized GET using JSON params and optional expected_rows on stdin")
    catalog = commands.add_parser("catalog-check", allow_abbrev=False,
                                  help="Query a registered queryOpenApi catalog and verify one definition")
    for command in (auth, query, catalog):
        command.add_argument("--config", required=True, help="Private local JSON file, mode 0600 on POSIX")
        command.add_argument("--timezone", default="Asia/Shanghai", help="Server time zone (default Asia/Shanghai)")
        command.add_argument("--timeout", type=int, default=15, help="Socket timeout in seconds (default 15)")
        command.add_argument("--insecure", action="store_true", help="Disable certificate verification for approved HTTPS tests")
    query.add_argument("--path", required=True, help="Registered GET path under /kapi, e.g. /v2/base/example/query")
    catalog.add_argument("--path", required=True, help="Registered /v2/<isv>/open/openapi_scriptapi/queryOpenApi path")
    catalog.add_argument("--name", help="Exact target name, requires --expected-path. Defaults to a self-check")
    catalog.add_argument("--expected-path", help="Expected urlformat for --name. Never sent as a request destination")
    catalog.add_argument("--expect-method-code", help="Compare httpmethod against the registered raw value")
    catalog.add_argument("--expect-version-code", help="Compare version against the registered raw value")
    query.add_argument("--field", required=True, action="append", help="Required scalar field in each row, repeat as needed")
    query.add_argument("--rows-key", default="rows", help="Array property inside data (default rows)")
    for command in (query, catalog):
        command.add_argument("--token-header", choices=("access_token", "accesstoken"), default="access_token")
    args = parser.parse_args(argv)
    if not 1 <= args.timeout <= 300:
        parser.error("--timeout must be between 1 and 300 seconds")
    report = auth_check(args)
    print(json.dumps(report, ensure_ascii=True))
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
