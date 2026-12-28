"""A local PostgreSQL check of scoped cleanup and structural recovery."""
from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0,str((Path(__file__).resolve().parents[3] / "skills" / "kingdee" / "kingdee-platform")/'scripts/kingdee_dev'))
import environment
import storage_cleanup as cleanup


def fixture(root, column=False, exclusive=True):
    entity='<BillEntity><Id>E</Id><TableName>tools</TableName></BillEntity>'
    prop='<TextField><Id>F</Id><Key>old</Key><FieldName>old</FieldName></TextField>'
    (root/'before.xml').write_text(f'<EntityMetadata><Id>E</Id><Items>{entity}{prop}</Items></EntityMetadata>')
    (root/'after.xml').write_text(f'<EntityMetadata><Id>E</Id><Items>{entity}</Items></EntityMetadata>')
    target={'schema':'public','table':'tools'}
    if column:
        target['column']='old'
    scope={'environment':'dev','database':'cleanup_fixture','entity':'E'}
    mapped=dict(target,owner='F') if column else dict(target,owner='E',role='main')
    catalog=dict(target,exists=True,dependencies=[],consumers=[])
    if column:
        catalog['tableExists']=True
    spec={'env':'dev','route':'fixture_route','database':'cleanup_fixture','form':'form_fixture',
          'entityCode':'entity_fixture','ownershipReference':'exclusive association receipt',
          'targets':[dict(target,exclusive=exclusive)],'before':'before.xml',
          'mapping':'mapping.json','readback':'readback.json'}
    spec.update(candidate='after.xml') if column else spec.update(retire='E')
    docs={'contract':spec, 'mapping':dict(scope,reference='original verified mapping',objects=[mapped]),
          'readback':dict(scope,catalog='independent catalog',objects=[catalog],platform={
              'reference':'registry after deletion','entityPresent':column,'absent':['F'] if column else []})}
    for name,data in docs.items():
        (root/(name+'.json')).write_text(json.dumps(data),encoding='utf-8')
    return root/'contract.json'


class EvidenceTest(unittest.TestCase):
    def test_exact_mapping_and_shared_target_rejected(self):
        with TemporaryDirectory() as temp, patch.object(environment,'selected','dev'):
            root=Path(temp)
            _,review=cleanup.storage_evidence(fixture(root,column=True))
            self.assertEqual(['F'],review['removed'])
            with self.assertRaisesRegex(ValueError,'归属有共享'):
                cleanup.storage_evidence(fixture(root,exclusive=False))


@unittest.skipUnless(os.environ.get('KINGDEE_STORAGE_TEST_POSTGRES_BIN'),'local PostgreSQL binaries not set')
class IsolatedTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import psycopg2
        cls.connect=staticmethod(psycopg2.connect)
        cls.pg=Path(os.environ['KINGDEE_STORAGE_TEST_POSTGRES_BIN'])
        temp=TemporaryDirectory(prefix='kd-ddl-',dir='/tmp')
        cls.addClassCleanup(temp.cleanup)
        cls.root=Path(temp.name)
        cls.socket=cls.root/'s'
        cls.socket.mkdir(mode=0o700)
        cls.loc={'host':str(cls.socket),'port':54981,'user':'fixture_owner'}
        cls.env={'PATH':os.defpath,'HOME':str(cls.root),'LANG':'C','LC_ALL':'C'}
        cls.pg_run('initdb','-D',cls.root/'data','--auth-local=trust','--auth-host=reject',
                   '-U','fixture_owner','--no-locale','-E','UTF8')
        cls.pg_run('pg_ctl','-D',cls.root/'data','-w','-l',cls.root/'pg.log',
                   '-o',f"-c listen_addresses='' -c unix_socket_permissions=0700 -k {cls.socket} -p 54981",'start')
        cls.addClassCleanup(lambda:cls.pg_run('pg_ctl','-D',cls.root/'data','-m','immediate','-w','stop'))
        with closing(cls.connect(dbname='postgres',**cls.loc)) as conn:
            conn.autocommit=True
            with conn.cursor() as q:
                q.execute('CREATE DATABASE cleanup_fixture')
        cls.service=cls.root/'pg_service.conf'
        cls.service.write_text('[fixture_writer]\nhost='+str(cls.socket)+'\nport=54981\nuser=fixture_owner\n')

    @classmethod
    def pg_run(cls,*args):
        process=subprocess.run([str(cls.pg/args[0]),*map(str,args[1:])],env=cls.env,
                               capture_output=True,text=True,timeout=35)
        if process.returncode:
            raise RuntimeError(process.stderr or process.stdout)

    def sql(self,sql):
        with closing(self.connect(dbname='cleanup_fixture',**self.loc)) as conn, conn, conn.cursor() as q:
            q.execute(sql)
            return q.fetchall() if q.description else None

    @contextmanager
    def read_cursor(self,_):
        from psycopg2.extras import RealDictCursor
        with closing(self.connect(dbname='cleanup_fixture',**self.loc)) as conn:
            conn.set_session(readonly=True)
            with conn,conn.cursor(cursor_factory=RealDictCursor) as q:
                yield q

    def setUp(self):
        self.sql('DROP VIEW IF EXISTS public.hold; DROP TABLE IF EXISTS public.tools; '
                 'CREATE TABLE public.tools(id integer PRIMARY KEY, old text, kept text)')
        temp=TemporaryDirectory(dir=self.root)
        self.case=Path(temp.name)
        self.addCleanup(temp.cleanup)
        for ctx in (patch.object(environment,'selected','dev'),patch.object(cleanup.database,'cursor',self.read_cursor),
                    patch.object(cleanup.database,'route_database',return_value='cleanup_fixture'),
                    patch.dict(os.environ,{'PGSERVICEFILE':str(self.service),'PATH':str(self.pg)+':'+os.defpath})):
            ctx.start()
            self.addCleanup(ctx.stop)

    def execute(self, column=False):
        spec,review=cleanup.storage_evidence(fixture(self.case,column=column))
        state={'entity':[{'fdata':'<Id>E</Id>'}],'runtime_entity':[{'fdata':'{"id":"E"}'}],
               'form':[],'runtime_form':[]}
        with patch.object(cleanup.database,'metadata_state',return_value=state if column else {key:[] for key in state}):
            plan=cleanup.plan_storage(spec,review)
            if plan['status']=='ready':
                result=cleanup.apply_storage(spec,review,plan,SimpleNamespace(approval_ref='approved local fixture',
                        write_service='fixture_writer',backup_dir=self.case/'saved'))
                self.assertEqual('verified',result['status'])
            return plan

    def test_empty_table_drop_and_backup_restore(self):
        self.assertEqual('ready',self.execute()['status'])
        self.assertEqual([(None,)],self.sql("SELECT to_regclass('public.tools')"))
        self.pg_run('pg_restore','--exit-on-error','--single-transaction','--host',self.socket,'--port',54981,
                    '--username','fixture_owner','--dbname','cleanup_fixture',self.case/'saved/structure.dump')
        self.assertEqual([(0,)],self.sql('SELECT COUNT(*) FROM public.tools'))
        self.assertEqual([('tools_pkey',)],self.sql("SELECT indexname FROM pg_indexes WHERE tablename='tools'"))

    def test_empty_column_preserves_rows_and_view_stops_cleanup(self):
        self.sql("INSERT INTO public.tools(id,kept) VALUES(1,'retained'); CREATE VIEW public.hold AS SELECT old FROM public.tools")
        self.assertIn('database-dependent-object',self.execute(column=True)['objects'][0]['blockers'])
        self.sql('DROP VIEW public.hold')
        self.assertEqual('ready',self.execute(column=True)['status'])
        self.assertEqual([(1,'retained')],self.sql('SELECT * FROM public.tools'))
        restore=json.loads((self.case/'saved/backup.json').read_text())['restoreColumns'][0]
        self.assertEqual('text',restore['sqlType'])
        self.sql('ALTER TABLE public.tools ADD COLUMN old text')
        self.assertEqual([(1,'retained',None)],self.sql('SELECT * FROM public.tools'))

    def test_data_arriving_after_backup_stops_locked_cleanup(self):
        spec,review=cleanup.storage_evidence(fixture(self.case))
        existing=cleanup.backup_structure

        def create_then_change(*args):
            backup=existing(*args)
            self.sql("INSERT INTO public.tools VALUES(2,'new','retained')")
            return backup

        with patch.object(cleanup.database,'metadata_state',return_value={}), patch.object(
                cleanup,'backup_structure',side_effect=create_then_change):
            cp=cleanup.plan_storage(spec,review)
            with self.assertRaisesRegex(ValueError,'授权计划快照已变化'):
                cleanup.apply_storage(spec,review,cp,SimpleNamespace(approval_ref='approved local fixture',
                        write_service='fixture_writer',backup_dir=self.case/'saved'))
        self.assertTrue((self.case/'saved/structure.dump').is_file())
        self.assertEqual([(2,'new','retained')],self.sql('SELECT * FROM public.tools'))

    def test_nonempty_table_and_column_both_block(self):
        self.sql("INSERT INTO public.tools VALUES(1,'used','untouched')")
        for column in (True,False):
            result=self.execute(column)
            self.assertIn('physical-data-present',result['objects'][0]['blockers'])
        self.assertFalse((self.case/'saved').exists())


if __name__=='__main__':
    unittest.main()
