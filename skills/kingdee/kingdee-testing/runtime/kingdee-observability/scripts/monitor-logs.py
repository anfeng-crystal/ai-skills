#!/usr/bin/env python3
"""Read or watch bounded Monitor logs using a reusable login session."""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.parse
from copy import copy
from datetime import datetime, timedelta, timezone
from pathlib import Path

from validate_query_plan import validate_plan
from redact import redact_text, redact_value
from monitor_client import (SHANGHAI, LOG_FIELDS, Client, MonitorError, AuthError, NetworkError,
                            acquire_session, configuration, iso, login, project_root, restore_session, save_session)

SQL = re.compile(r'(?i)\b(select|insert|update|delete|merge)\b')

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

def parse_timestamp_with_timezone(value):
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            raise ValueError()
        return parsed
    except ValueError:
        raise argparse.ArgumentTypeError('时间必须带时区，例如 2026-11-28T12:00:00+08:00') from None

def message_text(row, keys):
    text = ''.join(str(row.get(k) or '') for k in keys)
    text = html.unescape(re.sub(r'<[^>]+>', '', text))
    return '[包含 SQL，内容已隐藏]' if SQL.search(text) else redact_text(text)[:4000]

def normalized(row):
    tags = row.get('logtags') if isinstance(row.get('logtags'), dict) else {}
    result = {'timestamp': row.get('time') or row.get('@timestamp'), 'traceId': tags.get('traceId'),
              'service': row.get('appName'), 'instance': row.get('instanceId'),
              'logger': row.get('className'), 'method': row.get('methodName'), 'level': row.get('level'),
              'message': message_text(row, ('message', 'message2', 'stacktrace', 'stacktrace2'))}
    return {k: redact_text(v) if isinstance(v, str) else v for k, v in result.items() if v is not None}

def event_descriptions(types):
    names = {}
    for item in types or []:
        if not isinstance(item, dict) or not item.get('name'):
            continue
        name = item['name']
        names[name] = item.get('desc') or name
        for sub in item.get('subTypes') or []:
            if isinstance(sub, dict) and sub.get('name'):
                names[f'{name}/{sub["name"]}'] = sub.get('desc') or sub['name']
    return names

def event_time(value):
    try:
        return datetime.fromtimestamp(float(value) / 1000, SHANGHAI).strftime('%Y-%m-%d %H:%M:%S')
    except (TypeError, ValueError, OSError):
        return value

def normalized_event(row, descriptions):
    first = row.get('firstEventType') or ''
    second = row.get('secondEventType') or ''
    result = {'timestamp': event_time(row.get('timestamp')),
              'eventType': first, 'eventTypeDesc': descriptions.get(first, first),
              'eventName': second, 'eventNameDesc': descriptions.get(f'{first}/{second}', second),
              'service': row.get('appName'), 'instance': row.get('instanceId'),
              'appId': row.get('appId'), 'traceId': row.get('traceId'),
              'tenantId': row.get('tenantId'), 'accountId': row.get('accountId'),
              'userId': row.get('userId'), 'userName': row.get('userName'), 'ip': row.get('ip'),
              'detail': message_text(row, ('message', 'message2'))}
    return redact_value({k: v for k, v in result.items() if v})

def validate(args, start, end):
    filters = {'start': iso(start), 'end': iso(end), 'source': args.source}
    if args.slow_query:
        filters['slowQuery'] = True
    filters.update({key: getattr(args, attr) for key, attr in LOG_FIELDS if getattr(args, attr)})
    filters.update({key: value for key, value in (('eventType', args.event_type),
                                                  ('eventName', args.event_name)) if value})
    records = record_limit(args) or args.limit
    if args.mode == 'watch' and args.env == 'dev':
        # A continuous DEV watch has a bounded poll and an optional overall stop.
        records = min(records, args.limit)
    validate_plan({'mode': 'dev-query' if args.env == 'dev' else 'prod-readonly',
                   'scopeId': args.scope, 'targetRef': f'{args.env}-monitor',
                   'queryType': 'trace' if args.trace_id else 'time-window', 'filters': filters,
                   'maxRecords': records, 'approvalRef': args.approval_ref, 'redaction': True})

def record_limit(args):
    if args.mode == 'query':
        return min(args.limit, args.max_total or args.limit)
    return args.max_total

def request_options(args, remaining):
    # Client.query and Client.events both use limit as the server-side size.
    options = copy(args)
    if remaining:
        options.limit = min(args.limit, remaining)
    return options

def emit(text, output):
    print(text, flush=True)
    if output:
        output.write(text + '\n')
        output.flush()

def iter_unseen_rows(rows, seen, prune_before):
    """查询与监听跨时间窗口去重。返回首次遇到的整行，摘要仅用于判重。"""
    for row in rows:
        digest = hashlib.sha256(json.dumps(row, sort_keys=True, ensure_ascii=False).encode()).digest()
        if digest in seen:
            continue
        seen[digest] = time.monotonic()
        yield row
    if len(seen) > 20000:
        for key in [k for k, at in seen.items() if at < prune_before]:
            del seen[key]

def windows(start, end, minutes=60):
    cursor = start
    while cursor < end:
        stop = min(cursor + timedelta(minutes=minutes), end)
        yield cursor, stop
        cursor = stop

def fetch(client, args, start, stop, settings):
    if args.source == 'event':
        data = client.events(args, start, stop)
        return data['eventDataList'], data.get('eventTypeList') or []
    return client.query(args, start, stop, settings), []

def render(args, row, descriptions):
    return normalized_event(row, descriptions) if args.source == 'event' else normalized(row)

def build_parser():
    parser = argparse.ArgumentParser(description='Monitor 只读日志查询与监听；所有时间需带时区。')
    parser.add_argument('mode', choices=('login', 'query', 'watch'))
    parser.add_argument('--env', choices=('prod', 'dev'), default='dev', help='环境，默认 dev')
    parser.add_argument('--config', type=Path,
                        help='权限为 600 的本地配置文件')
    parser.add_argument('--session', type=Path, help='登录态缓存文件')
    parser.add_argument('--no-session', action='store_true', help='不读取也不写入登录态缓存')
    parser.add_argument('--scope', help='本次查询范围标识')
    parser.add_argument('--approval-ref', help='本次生产只读查询授权依据')
    parser.add_argument('--start', type=parse_timestamp_with_timezone)
    parser.add_argument('--end', type=parse_timestamp_with_timezone)
    parser.add_argument('--service', help='AppName')
    parser.add_argument('--level', choices=('INFO', 'WARN', 'ERROR', 'DEBUG'))
    parser.add_argument('--slow-query', action='store_true', help='只看慢查询（日志库）')
    parser.add_argument('--source', choices=('log', 'event'), default='log', help='log 日志查询，event 事件日志')
    for flag in ('--trace-id', '--instance-id', '--tenant-id', '--app-id', '--ip', '--account-id',
                 '--user-id', '--user-name', '--class-name', '--method-name', '--op-key', '--op-method',
                 '--form-id', '--form-name', '--keyword', '--event-type', '--event-name'):
        parser.add_argument(flag)
    parser.add_argument('--limit', type=int, default=100, help='单次查询最多返回条数，1–1000')
    parser.add_argument('--max-total', type=int, default=0, help='累计读取上限，含重复行。0 沿用查询或生产监听的 limit，DEV 监听不设总上限')
    parser.add_argument('--duration', type=int, default=120, help='监听秒数，0 表示直到 Ctrl+C')
    parser.add_argument('--interval', type=int, default=10, help='轮询间隔秒数，5–600')
    parser.add_argument('--captcha', choices=('auto', 'manual'), default='auto', help='登录验证码方式')
    parser.add_argument('--login-attempts', type=int, default=6, help='自动验证码最多尝试次数，1–8')
    parser.add_argument('--brief', action='store_true', help='只返回指定 Trace 最早的已观测错误，保留脱敏回执')
    parser.add_argument('--output', type=Path, help='可选：新建脱敏 JSONL 文件，不覆盖')
    return parser

def check_args(parser, args):
    if args.brief and (args.mode != 'query' or args.source != 'log' or not args.output or not args.trace_id):
        parser.error('--brief 要求 query 日志、--trace-id 和新的 --output 路径')
    if args.mode in ('query', 'watch') and not all((v or '').strip() for v in (args.scope, args.approval_ref)):
        parser.error('query/watch 必须指定 --scope 和 --approval-ref')
    if not 1 <= args.limit <= 1000 or not 0 <= args.max_total or not 1 <= args.login_attempts <= 8:
        parser.error('limit 1–1000；max-total 不小于 0；login-attempts 1–8')
    if args.mode == 'query' and (not args.start or not args.end):
        parser.error('query 必须指定 --start 和 --end')
    if args.mode == 'query':
        unit = 1_000_000 if args.source == 'event' else 1_000
        if any(t.microsecond % unit for t in (args.start, args.end)):
            parser.error('Monitor 事件只支持整秒，普通日志只支持整毫秒。请按授权范围指定起止时间。')
    if args.mode == 'watch' and (args.start or args.end or args.duration < 0 or args.duration > 86400
                                 or not 5 <= args.interval <= 600):
        parser.error('watch 不接受起止时间；duration 0–86400，interval 5–600 秒')
    log_only = ('level', 'class_name', 'method_name', 'op_key', 'op_method', 'form_id', 'form_name', 'slow_query')
    if args.source == 'log' and (args.event_type or args.event_name):
        parser.error('--event-type/--event-name 仅用于 --source event')
    if args.source == 'event' and any(getattr(args, key) for key in log_only):
        parser.error('--level/--class-name/--method-name/--op-*/--form-*/--slow-query 仅用于 --source log')
    filters = [getattr(args, attr) for _, attr in LOG_FIELDS] + [args.event_type, args.event_name]
    if any(value is not None and not value.strip() for value in filters):
        parser.error('筛选条件不能为空白')
    if args.mode == 'watch' and not any(filters):
        parser.error('watch 至少指定一个筛选条件：TraceId、服务、类名、关键字、事件类型等')

def log_time(value):
    try:
        if isinstance(value, (int, float)) or str(value).isdigit():
            return datetime.fromtimestamp(float(value) / 1000, timezone.utc)
        value = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return value if value.tzinfo else value.replace(tzinfo=SHANGHAI)
    except (ValueError, OverflowError, OSError):
        return None


def run_query(client, args, settings, output):
    brief = getattr(args, 'brief', False)
    first = None
    count = errors = skipped = 0
    limited = unordered = False
    code = 0
    start, end = args.start, args.end
    descriptions, seen, remaining = {}, {}, record_limit(args)
    for cursor, stop in windows(start, end):
        options = request_options(args, remaining)
        try:
            rows, types = fetch(client, options, cursor, stop, settings)
        except NetworkError:
            time.sleep(3)
            rows, types = fetch(client, options, cursor, stop, settings)
        descriptions.update(event_descriptions(types))
        if len(rows) >= options.limit:
            limited = True
            print('警告：单次返回达到上限，结果可能不完整；请缩小时间或筛选范围。', file=sys.stderr)
        for row in iter_unseen_rows(rows[:options.limit], seen, 0):
            event = render(args, row, descriptions)
            if not brief:
                emit(json.dumps(event, ensure_ascii=False), output)
                continue
            if event.get('traceId') != args.trace_id:
                skipped += 1
                continue
            count += 1
            output.write(json.dumps(event, ensure_ascii=False) + '\n')
            if event.get('level') in ('ERROR', 'FATAL'):
                errors += 1
                stamp = log_time(event.get('timestamp'))
                if stamp is None:
                    unordered = True
                elif not first or stamp < first[0]:
                    first = (stamp, count, event)
        remaining -= len(rows)
        if remaining < 0 or (not remaining and stop < end):
            print('本次查询已达读取上限，未能覆盖全部结果。', file=sys.stderr)
            code = 2
            break
    if brief:
        output.flush()
        status = 'unordered' if unordered else 'error' if errors else 'no-error' if count else 'no-match'
        summary = dict(status=status, env=args.env, traceId=args.trace_id, operation=args.op_key,
                       start=iso(start), end=iso(end), matched=count, errors=errors, ignored=skipped,
                       limited=limited, evidence=str(args.output))
        if first and not unordered:
            event = first[2]
            summary.update(line=first[1], timestamp=event['timestamp'], instance=event.get('instance'),
                           message=event.get('message', '')[:240])
        print(json.dumps(summary, ensure_ascii=False))
    elif not seen:
        print('在指定时间和筛选范围内未查到记录。', file=sys.stderr)
    return code

def run_watch(client, config, args, settings, session_path, output):
    start = datetime.now(timezone.utc)
    # Do not truncate the first instant back into time preceding the watch.
    unit = 1_000_000 if args.source == 'event' else 1_000
    start += timedelta(microseconds=(-start.microsecond) % unit)
    end = start + timedelta(seconds=args.duration) if args.duration else None
    remaining = record_limit(args)
    window = f'{args.duration} 秒' if end else '直到 Ctrl+C'
    print(f'开始监听（{window}，间隔 {args.interval} 秒）。', file=sys.stderr)
    seen, descriptions, count = {}, {}, 0
    cursor, last_beat, last_login, failures = start, time.monotonic(), 0.0, 0
    try:
        while True:
            now = datetime.now(timezone.utc)
            stop = min(now, end) if end else now
            stop -= timedelta(microseconds=stop.microsecond % unit)
            if stop <= cursor:
                time.sleep((cursor - now).total_seconds() + unit / 1_000_000)
                continue
            if stop - cursor > timedelta(minutes=60):
                stop = cursor + timedelta(minutes=60)
            options = request_options(args, remaining)
            try:
                rows, types = fetch(client, options, cursor, stop, settings)
            except AuthError:
                if time.monotonic() - last_login < 600:
                    raise
                print('登录状态失效，尝试重新登录。', file=sys.stderr)
                client.reset()
                settings = restore_session(client, session_path) if session_path else None
                if settings is None:
                    login(client, config['username'], config['password'], args.captcha,
                          args.login_attempts, sys.stdin.isatty())
                    settings = client.settings()
                    if session_path:
                        save_session(client, session_path)
                last_login = time.monotonic()
                print('重新登录成功，继续监听。', file=sys.stderr)
                continue
            except NetworkError as exc:
                failures += 1
                if failures > 5:
                    raise
                print(f'本次轮询失败（{failures}/5）：{exc}', file=sys.stderr)
                time.sleep(min(args.interval, 30))
                continue
            failures = 0
            descriptions.update(event_descriptions(types))
            if len(rows) >= options.limit:
                print('警告：单次返回达到上限，结果可能不完整；请缩小筛选范围。', file=sys.stderr)
            new = 0
            for row in iter_unseen_rows(rows[:options.limit], seen, time.monotonic() - 600):
                new += 1
                count += 1
                emit(json.dumps(render(args, row, descriptions), ensure_ascii=False), output)
            if len(rows) > options.limit:
                print('响应超过请求上限，停止监听。', file=sys.stderr)
                return 2
            if remaining:
                remaining -= len(rows)
                if remaining <= 0:
                    print(f'已达到读取上限 {args.max_total} 条，去重后输出 {count} 条，停止监听。', file=sys.stderr)
                    return 0
            stamp = datetime.now().astimezone().strftime('%H:%M:%S')
            if new:
                print(f'[{stamp}] 新增 {new} 条，累计 {count} 条。', file=sys.stderr)
                last_beat = time.monotonic()
            elif time.monotonic() - last_beat >= 60:
                print(f'[{stamp}] 监听中，暂无新增。', file=sys.stderr)
                last_beat = time.monotonic()
            if end and stop >= end:
                break
            cursor = max(start, stop - timedelta(seconds=15))
            wait = args.interval if not end else min(
                args.interval, max(0.0, (end - datetime.now(timezone.utc)).total_seconds()))
            time.sleep(wait)
    except KeyboardInterrupt:
        print('监听已停止。', file=sys.stderr)
        return 0
    print('监听完成；相同内容可能被合并，延迟超过重叠窗口的日志可能遗漏。', file=sys.stderr)
    return 0

def main():
    parser = build_parser()
    args = parser.parse_args()
    check_args(parser, args)
    config_dir = Path(os.environ.get('KINGDEE_MONITOR_CONFIG_DIR') or project_root() / 'monitor-tools' / 'config').expanduser()
    config_path = (args.config or config_dir / f'monitor-{args.env}.json').expanduser()
    session_path = None if args.no_session else (args.session or config_path.with_name(config_path.stem + '-session.json'))
    try:
        for file in (config_path, session_path):
            if file is None:
                continue
            for name in {file.name, file.resolve().name}:
                label = re.fullmatch(r'monitor-(dev|prod)(?:-session)?\.json', name, re.I)
                if label and label[1].lower() != args.env:
                    raise MonitorError('配置或会话文件的环境与 --env 不符。')
        if session_path and config_path.resolve() == session_path.resolve():
            raise MonitorError('会话缓存须使用单独文件。')
        if args.mode == 'query':
            if args.end - args.start > timedelta(hours=24):
                raise MonitorError('单次查询范围不能超过 24 小时。')
            validate(args, args.start, args.end)
        elif args.mode == 'watch':
            if args.env == 'prod' and (not 0 < args.duration <= 3600 or args.max_total > 1000):
                raise MonitorError('生产监听须限定在一小时及 1000 条记录以内。')
            if args.env == 'prod' and not args.max_total:
                args.max_total = args.limit
            start = datetime.now(timezone.utc)
            validate(args, start, start + timedelta(seconds=args.duration or 60))
        config = configuration(config_path)
        if config.get('environment', args.env) != args.env:
            raise MonitorError('Monitor 配置声明的环境与 --env 不符。')
        canonical = config_dir / f'monitor-{args.env}.json'
        if config_path.resolve() != canonical.resolve():
            if canonical.is_file():
                if config['base_url'].rstrip('/') != configuration(canonical)['base_url'].rstrip('/'):
                    raise MonitorError('所选 Monitor 地址与目标环境配置不符。')
            elif config_path.resolve().name != canonical.name and config.get('environment') != args.env:
                raise MonitorError('自定义 Monitor 配置须声明与 --env 一致的 environment。')
        base = urllib.parse.urlsplit(config['base_url'])
        allowed_schemes = ('https', 'http') if args.env == 'dev' else ('https',)
        if base.scheme not in allowed_schemes or not base.hostname or base.username or base.password or base.query \
                or base.fragment or not base.path.endswith('/monitor/eye/'):
            raise MonitorError('配置中的 Monitor 地址无效。')
        client = Client(config['base_url'])
        settings = acquire_session(client, config, args, session_path)
        if args.mode == 'login':
            return 0
        output = os.fdopen(os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
                           'w', encoding='utf-8') if args.output else None
        try:
            if args.mode == 'query':
                return run_query(client, args, settings, output)
            return run_watch(client, config, args, settings, session_path, output)
        finally:
            if output:
                output.close()
    except (MonitorError, ValueError, OSError, ImportError) as exc:
        print(f'查询停止：{exc}', file=sys.stderr)
        return 1
    except (EOFError, KeyboardInterrupt):
        print('已停止。', file=sys.stderr)
        return 1

if __name__ == '__main__':
    sys.exit(main())
