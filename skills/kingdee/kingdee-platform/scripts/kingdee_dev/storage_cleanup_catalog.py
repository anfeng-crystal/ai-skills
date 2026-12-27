"""PostgreSQL catalog checks for an exact, already verified storage target."""
from hashlib import sha256
import json

from reconcile_query import identifier


def identity(query):
    query.execute("""
        SELECT current_database() AS database, inet_server_addr()::text AS address,
               current_setting('port') AS port, pg_postmaster_start_time()::text AS started,
               pg_is_in_recovery() AS replica, current_setting('transaction_read_only') AS read_only
    """)
    return dict(query.fetchone())


def qualified(target):
    return f'{identifier(target["schema"])}.{identifier(target["table"])}'


def describe(query, target):
    query.execute("""
        SELECT c.oid, c.relkind, c.relispartition, c.relrowsecurity, c.reltoastrelid, c.reltype,
               c.reltablespace, c.reloptions, obj_description(c.oid,'pg_class') AS comment,
               pg_get_userbyid(c.relowner) AS owner, c.relpersistence, c.relacl::text AS acl,
               EXISTS(SELECT 1 FROM pg_inherits WHERE inhrelid=c.oid OR inhparent=c.oid) AS inherited
        FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname=%s AND c.relname=%s
    """, (target['schema'], target['table']))
    relation = query.fetchone()
    if relation is None:
        return {'tableExists': False, 'exists': False}
    relation = dict(relation)
    oid = relation['oid']
    query.execute("""
        SELECT a.attnum, a.attname, format_type(a.atttypid,a.atttypmod) AS sql_type,
               a.attnotnull, a.attgenerated, a.attidentity, a.attcollation=0 OR a.attcollation=t.typcollation AS default_collation,
               pg_get_expr(d.adbin,d.adrelid) AS default_value,
               col_description(a.attrelid,a.attnum) AS comment, a.attacl::text AS acl
        FROM pg_attribute a JOIN pg_type t ON t.oid=a.atttypid
        LEFT JOIN pg_attrdef d ON d.adrelid=a.attrelid AND d.adnum=a.attnum
        WHERE a.attrelid=%s AND a.attnum>0 AND NOT a.attisdropped ORDER BY a.attnum
    """, (oid,))
    columns = [dict(row) for row in query.fetchall()]
    column = target.get('column')
    selected = next((item for item in columns if item['attname']==column), None)
    if column and selected is None:
        return {'tableExists': True, 'exists': False, 'oid': oid, 'columns': columns}
    attnum = selected['attnum'] if selected else None
    query.execute("""
        SELECT pg_describe_object(d.classid,d.objid,d.objsubid) AS object,
               d.deptype, d.objid, d.classid::regclass::text AS kind, COALESCE(i.indrelid=%s,false) AS own_index,
               COALESCE(k.conrelid=%s AND k.contype IN ('p','u','c','x'),false) AS own_constraint
        FROM pg_depend d
        LEFT JOIN pg_index i ON d.classid='pg_class'::regclass AND i.indexrelid=d.objid
        LEFT JOIN pg_constraint k ON d.classid='pg_constraint'::regclass AND k.oid=d.objid
        WHERE d.refclassid='pg_class'::regclass AND d.refobjid=%s
            AND (%s::integer IS NULL OR d.refobjsubid=%s)
        ORDER BY d.classid,d.objid,d.objsubid,d.refobjsubid
    """, (oid, oid, oid, attnum, attnum))
    dependencies = [dict(row) for row in query.fetchall()]
    query.execute("""
        SELECT 'index' AS kind, pg_get_indexdef(i.indexrelid) AS definition
        FROM pg_index i WHERE i.indrelid=%s
        UNION ALL
        SELECT 'constraint', pg_get_constraintdef(c.oid)
        FROM pg_constraint c WHERE c.conrelid=%s
        UNION ALL
        SELECT 'trigger', pg_get_triggerdef(t.oid)
        FROM pg_trigger t WHERE t.tgrelid=%s AND NOT t.tgisinternal
        ORDER BY kind,definition
    """, (oid, oid, oid))
    structural = [dict(row) for row in query.fetchall()]
    return {'tableExists': True, 'exists': True, 'oid': oid, 'relation': relation, 'columns': columns,
            'column': selected, 'dependencies': dependencies, 'structural': structural}


def blockers(target, state):
    if not state['tableExists'] or not state['exists']:
        return ['catalog-target-not-present']
    relation = state['relation']
    problems = []
    if relation['relkind'] != 'r' or relation['relispartition'] or relation['inherited']:
        problems.append('not-a-plain-unpartitioned-table')
    if relation['relrowsecurity']:
        problems.append('row-security-cannot-prove-empty')
    selected = state['column']
    if selected and (selected['attnotnull'] or not selected['default_collation'] or selected['default_value'] is not None
                     or selected['attgenerated'] or selected['attidentity'] or selected['acl']):
        problems.append('unsupported-column-restoration-contract')
    for item in state['dependencies']:
        intrinsic = ((item['kind'] == 'pg_class' and item['objid'] == relation['reltoastrelid'])
                     or (item['kind'] == 'pg_type' and item['objid'] == relation['reltype']))
        if target.get('column') or not (item['deptype'] in ('a','i') and (
                intrinsic or item['kind'] == 'pg_attrdef' or item['own_index'] or item['own_constraint'])):
            problems.append('database-dependent-object')
            break
    if not target.get('column') and any(x['kind']=='trigger' for x in state['structural']):
        problems.append('table-has-user-trigger')
    return problems


def inspect(query, target):
    state = describe(query, target)
    problems = blockers(target, state)
    if not problems:
        where = f' WHERE {identifier(target["column"])} IS NOT NULL' if target.get('column') else ''
        query.execute(f'SELECT 1 FROM ONLY {qualified(target)}{where} LIMIT 1')
        if query.fetchone() is not None:
            problems.append('physical-data-present')
    state['blockers'] = problems
    return state


def fingerprint(data):
    return sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()


def inspect_all(query, targets):
    return [inspect(query, target) for target in targets]


def assert_final(query, targets, previous):
    # Check exact physical names, and non-deleted columns on preserved tables.
    removed = {}
    for target in targets:
        if target.get('column'):
            removed.setdefault(qualified(target), set()).add(target['column'])
    final = []
    for target, prior in zip(targets, previous):
        state = describe(query, target)
        if state['exists']:
            raise ValueError('物理对象仍存在')
        if target.get('column'):
            retained = [col for col in prior['columns'] if col['attname'] not in removed[qualified(target)]]
            if not state['tableExists'] or state['oid'] != prior['oid'] or state['columns'] != retained:
                raise ValueError('原表标识或保留列发生未授权变化')
        elif state['tableExists']:
            raise ValueError('整表清理后仍有同名对象')
        else:
            query.execute('SELECT 1 FROM pg_class WHERE oid=%s', (prior['oid'],))
            if query.fetchone() is not None:
                raise ValueError('原对象标识仍存在')
        final.append(state)
    return final
