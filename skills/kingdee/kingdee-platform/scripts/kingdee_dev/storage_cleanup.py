"""Plan and apply precisely mapped, independently verified empty storage cleanup."""
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import database
import environment
from reconcile import load_json
from reconcile_query import fields, identifier
from storage_cleanup_catalog import assert_final, fingerprint, identity, inspect_all, qualified


def add_storage_cleanup_command(commands):
    menu = commands.add_parser('storage-cleanup', help='元数据删除回读后计划或清理专属空表、空列')
    modes = menu.add_subparsers(dest='mode', required=True)
    for mode in ('plan', 'apply'):
        command = modes.add_parser(mode)
        command.add_argument('--contract', type=Path, required=True)
        command.set_defaults(timeout=60, verify_timeout=0, handler=run_storage_cleanup)
        if mode == 'apply':
            command.add_argument('--plan', type=Path, required=True, help='复核通过的只读计划回执')
            command.add_argument('--approval-ref', required=True, help='目标环境和对象的清理授权记录')
            command.add_argument('--write-service', required=True, help='现有获准的 libpq 写连接服务名')
            command.add_argument('--backup-dir', type=Path, required=True, help='本次独占、尚不存在的备份目录')


def reference(value):
    return isinstance(value, str) and value.strip() == value and len(value) > 2 and value.lower() not in (
        'unknown','todo','none','tbd','n/a','待确认')


def key(target):
    return target['schema'], target['table'], target.get('column')


def storage_evidence(path):
    spec = load_json(path)
    required = ('env','route','database','form','entityCode','before','mapping','readback',
                'targets','ownershipReference')
    fields(spec, required + ('candidate','retire'), required)
    if spec['env'] != environment.selected:
        raise ValueError('清理契约、平台回读与 CLI 的环境须一致')
    if (not all(reference(spec[key]) for key in ('database','form','entityCode','ownershipReference'))
            or not isinstance(spec['route'],str) or not spec['route']):
        raise ValueError('须记录工程业务库路由、物理库、对象与专属归属证据')
    strategies = [name for name in ('candidate','retire') if name in spec]
    if len(strategies) != 1 or not isinstance(spec[strategies[0]], str) or not spec[strategies[0]].strip():
        raise ValueError('须提供回导后候选实体或原实体撤销标识')
    targets = spec['targets']
    if not isinstance(targets,list) or not 1 <= len(targets) <= 50:
        raise ValueError('须精确列出 1 至 50 个清理对象')
    for target in targets:
        fields(target, ('schema','table','column','exclusive'), ('schema','table','exclusive'))
        qualified(target)
        if 'column' in target:
            identifier(target['column'])
        if target['exclusive'] is not True:
            raise ValueError('归属有共享、未知或未确认的对象不能清理')
    keys = {key(target) for target in targets}
    if len(keys) != len(targets) or any((schema,table,None) in keys for schema,table,column in keys if column):
        raise ValueError('重复对象或表列清理范围重叠')
    documents = {name: (path.parent / spec[name]).resolve() for name in ('before','mapping','readback')}
    if 'candidate' in spec:
        documents['candidate'] = (path.parent / spec['candidate']).resolve()
    if not all(file.is_file() for file in documents.values()):
        raise ValueError('映射、原件、候选或平台独立回读文件缺失')
    mapping = load_json(documents['mapping'])
    if mapping.get('environment') != spec['env'] or mapping.get('database') != spec['database']:
        raise ValueError('原存储映射的环境或物理库与清理契约不符')
    guard = Path(__file__).resolve().parents[3] / 'kingdee-metadata-change/scripts/metadata_package_guard.py'
    action = ['--candidate', str(documents['candidate'])] if 'candidate' in spec else ['--retire', spec['retire']]
    out = subprocess.run([sys.executable,str(guard),'review-storage',str(documents['before']),*action,
                          '--mapping',str(documents['mapping']),'--readback',str(documents['readback'])],
                         text=True,capture_output=True,timeout=30)
    try:
        review = json.loads(out.stdout)
    except ValueError:
        raise ValueError('无法读取独立元数据清理检查结果') from None
    if (out.returncode not in (0,2) or review.get('status') not in ('verified','incomplete') or review.get('error')
            or not review.get('removed') or any(issue['reason']!='residual' for issue in review.get('issues',[]))):
        raise ValueError('原始映射、平台删除回读或独立引用检查未通过')
    if {key(obj) for obj in review['objects'] if not obj.get('retain')} != keys:
        raise ValueError('清理对象范围与原存储映射不完全一致')
    spec['documentHashes'] = {name:sha256(file.read_bytes()).hexdigest() for name,file in documents.items()}
    return spec, review


def recheck_platform(spec, review):
    state = database.metadata_state(spec['form'],spec['entityCode'])
    if 'retire' in spec:
        if any(state.values()):
            raise ValueError('目标实体或表单在当前设计态或运行态仍存在')
        return
    if not (state['entity'] and state['runtime_entity']):
        raise ValueError('保留实体缺少当前设计态或运行态回读')
    for row in state['entity'] + state['runtime_entity'] + state['form'] + state['runtime_form']:
        value = str(row.get('fdata',''))
        for removed in review['removed']:
            if row.get('fkey') == removed or any(re.search(pattern,value) for pattern in (
                    r'"' + re.escape(removed) + r'"', r'>\s*' + re.escape(removed) + r'\s*<')):
                raise ValueError('现行元数据仍存在待移除定义或引用')


def instance(value):
    return {name:value[name] for name in ('database','address','port','started','replica')}


def plan_storage(spec, review):
    recheck_platform(spec, review)
    dbname = database.route_database(spec['route'])
    if dbname != spec['database']:
        raise ValueError('工程库路由与原物理库不一致')
    with database.cursor(dbname) as query:
        location = identity(query)
        current = inspect_all(query,spec['targets'])
    if location['database'] != dbname:
        raise ValueError('只读连接未到达指定物理库')
    states = []
    for target, data in zip(spec['targets'],current):
        states.append({'target':target,'oid':data.get('oid'),'blockers':data['blockers'],
                       'structure':fingerprint(data)})
    return {'status':'blocked' if any(row['blockers'] for row in states) or location['replica'] else 'ready',
            'env':spec['env'],'route':spec['route'],'scope':fingerprint(spec),
            'instance':instance(location),'objects':states}


def write_private(path,payload):
    with path.open('x',encoding='utf-8') as stream:
        os.fchmod(stream.fileno(),0o600)
        json.dump(payload,stream,ensure_ascii=False,indent=2)
        stream.write('\n')


def backup_structure(connection, targets, destination, dsn):
    pg_dump = shutil.which('pg_dump')
    pg_restore = shutil.which('pg_restore')
    if pg_dump is None or pg_restore is None:
        raise ValueError('需备有匹配目标主版本的 pg_dump 和 pg_restore')
    destination.mkdir(mode=0o700)
    dump = destination / 'structure.dump'
    tables = sorted({qualified(target) for target in targets})
    with connection.cursor() as query:
        query.execute('SELECT pg_export_snapshot()')
        snapshot = query.fetchone()[0]
    command = [pg_dump,'--no-password','--schema-only','--format=custom','--strict-names',
               '--snapshot',snapshot,'--dbname',dsn,'--file',str(dump)]
    for pattern in tables:
        command.extend(['--table',pattern])
    proc = subprocess.run(command,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=90)
    if proc.returncode or not dump.is_file() or not dump.stat().st_size:
        raise ValueError('结构备份失败，未执行物理清理')
    dump.chmod(0o600)
    items = subprocess.run([pg_restore,'--list',str(dump)],capture_output=True,text=True,timeout=20)
    if items.returncode or not re.search(r'\bTABLE\b',items.stdout):
        raise ValueError('结构备份无法读取，未执行物理清理')
    listing = [f'{target["schema"]} {target["table"]}' for target in targets]
    if any(not re.search(r'\bTABLE\s+'+re.escape(entry)+r'\s',items.stdout) for entry in listing):
        raise ValueError('结构备份未覆盖每个目标表')
    return {'path':str(dump),'sha256':sha256(dump.read_bytes()).hexdigest(),'bytes':dump.stat().st_size}


def still_matches(query, spec, plan):
    current = inspect_all(query,spec['targets'])
    if any(row['blockers'] or fingerprint(row)!=old['structure'] for row,old in zip(current,plan['objects'])):
        raise ValueError('授权计划快照已变化，重新核对后再继续')
    return current


def apply_storage(spec, review, plan, args):
    from psycopg2 import connect
    from psycopg2.extras import RealDictCursor
    from psycopg2.extensions import make_dsn

    if not reference(args.approval_ref) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,64}',args.write_service):
        raise ValueError('必须提供清理授权引用和已配置的写连接服务名')
    if plan.get('status')!='ready' or plan!=plan_storage(spec,review):
        raise ValueError('仅可执行与当前独立复核完全一致的可用计划')
    if args.backup_dir.exists() or args.backup_dir.is_symlink():
        raise ValueError('备份目录须为本次独占的新目录')
    dsn = make_dsn(service=args.write_service,dbname=spec['database'],connect_timeout=5)
    with database.database_errors(), closing(connect(dsn)) as writer:
        writer.set_session(isolation_level='REPEATABLE READ')
        with writer, writer.cursor(cursor_factory=RealDictCursor) as query:
            location=identity(query)
            if instance(location)!=plan['instance'] or location['replica'] or location['read_only']!='off':
                raise ValueError('写连接与审核实例不一致、指向备库或仍为只读')
            query.execute("SET LOCAL statement_timeout = '15s'")
            previous=still_matches(query,spec,plan)
            backup=backup_structure(writer,spec['targets'],args.backup_dir,dsn)
            recovery=[]
            for target,prior in zip(spec['targets'],previous):
                if target.get('column'):
                    column=prior['column']
                    recovery.append({'table':qualified(target),'column':column['attname'],
                                     'sqlType':column['sql_type'],'comment':column['comment']})
            write_private(args.backup_dir/'backup.json',{'backup':backup,'restoreColumns':recovery,
                          'plan':plan,'approvalReference':args.approval_ref})
        # New READ COMMITTED transaction, first acquire all locks, then recheck.
        writer.set_session(isolation_level='READ COMMITTED')
        recheck_platform(spec,review)
        with writer, writer.cursor(cursor_factory=RealDictCursor) as query:
            query.execute("SET LOCAL lock_timeout = '4s'")
            query.execute("SET LOCAL statement_timeout = '15s'")
            if instance(identity(query))!=plan['instance']:
                raise ValueError('复核后的数据库实例已变化')
            for table in sorted({qualified(target) for target in spec['targets']}):
                query.execute(f'LOCK TABLE ONLY {table} IN ACCESS EXCLUSIVE MODE')
            previous=still_matches(query,spec,plan)
            for target in spec['targets']:
                table=qualified(target)
                if target.get('column'):
                    query.execute(f'ALTER TABLE ONLY {table} DROP COLUMN {identifier(target["column"])} RESTRICT')
                else:
                    query.execute(f'DROP TABLE {table} RESTRICT')
            assert_final(query,spec['targets'],previous)
    with database.cursor(spec['database']) as verifier:
        if instance(identity(verifier))!=plan['instance']:
            raise ValueError('DDL 已提交，独立回读连接目标不符。须核实库状态后续办')
        assert_final(verifier,spec['targets'],previous)
    return {'status':'verified','env':spec['env'],'route':spec['route'],'objects':spec['targets'],'backup':backup}


def run_storage_cleanup(args):
    spec, review = storage_evidence(args.contract)
    result = (plan_storage(spec,review) if args.mode=='plan' else
              apply_storage(spec,review,load_json(args.plan),args))
    print(json.dumps(result,ensure_ascii=False))
    return 0 if result['status'] in ('ready','verified') else 1
