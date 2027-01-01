"""Exercise each single directory outside the checkout, without another Kingdee installation."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[2] / 'skills' / 'kingdee'


def verify(work):
    env = {k: os.environ[k] for k in ('PATH', 'SYSTEMROOT', 'JAVA_HOME', 'LANG', 'LC_ALL',
                                      'PATHEXT', 'COMSPEC') if k in os.environ}
    home = work / 'home'
    home.mkdir()
    env.update(HOME=str(home), USERPROFILE=str(home), PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1',
               TMPDIR=str(work), TEMP=str(work), TMP=str(work), PIP_NO_INDEX='1', npm_config_offline='true')
    cwd = work / '外部 目录'
    cwd.mkdir()

    def run(*command, expected=0):
        process = subprocess.run(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                 capture_output=True, encoding='utf-8', timeout=90)
        if process.returncode != expected:
            raise RuntimeError(f"{command[:3]} exited {process.returncode}\n{process.stderr[-600:]}")
        return process.stdout

    folders = sorted(p.parent for p in ROOT.glob('kingdee-*/SKILL.md'))
    assert len(folders) == 18
    for folder in folders:
        name = folder.name
        skill = work / '独立 入口'
        shutil.copytree(folder, skill, ignore=shutil.ignore_patterns(
            '.venv', '.metadata_cache', '__pycache__', 'tests', 'evals', '*.class', '*.pyc'))
        assert list(skill.rglob('SKILL.md')) == [skill / 'SKILL.md']
        assert not any(p.is_symlink() for p in skill.rglob('*'))
        assert (skill / 'agents/openai.yaml').is_file()
        scripts = skill / 'scripts'

        def py(script, *args, expected=0):
            return run(sys.executable, '-B', (scripts / script).resolve(), *args, expected=expected)

        if name in ('kingdee-platform', 'kingdee-testing'):
            for cmd in ('kingdee-platform.py', 'kingdee-menu.py', 'kingdee-dev.py', 'kingdee-dev-menu.py'):
                assert 'usage' in py(cmd, '--help').lower()
            assert '--template' in py('kingdee-platform.py', 'metadata', 'review-formulas', '--help')
            if name == 'kingdee-testing':
                assert 'regression' in py('kingdee-accept.py', '--help')
                # A broken local copy must not execute commands from a sibling skill.
                with tempfile.TemporaryDirectory(dir=work) as td:
                    layout = Path(td)
                    copy = layout / name
                    (copy / 'runtime').mkdir(parents=True)
                    (copy / 'scripts').mkdir()
                    shutil.copytree(skill / 'runtime/kingdee-platform', layout / 'kingdee-platform')
                    for cmd in ('kingdee-menu.py', 'kingdee-platform.py'):
                        path = copy / 'scripts' / cmd
                        shutil.copyfile(scripts / cmd, path)
                        broken = subprocess.run([sys.executable, '-B', path, '--help'], cwd=cwd, env=env,
                                                capture_output=True, encoding='utf-8', timeout=15)
                        assert broken.returncode == 1 and '缺少平台运行文件' in broken.stderr
                assert '--datacenter-id' in py('resolve-business-db.py', '--help')
        elif name == 'kingdee-metadata-analyzer':
            assert 'usage' in py('audit_dym.py', '--help').lower()
            assert 'usage' in py('resolve-business-db.py', '--help').lower()
        elif name == 'kingdee-metadata-change':
            assert '--control-key' in py('metadata_package_guard.py', 'review-batch', '--help')
            assert '--environment' in py('metadata_knowledge.py', 'copy-knowledge', '--help')
            for environment in ('dev','prod'):
                result = json.loads(py('metadata_knowledge.py', 'verify-knowledge', '@' + environment))
                assert result['status'] == 'valid' and result['source']['environment'] == environment
        elif name == 'kingdee-kingscript':
            assert (skill / 'references/examples/plugins/插件示例/表单插件.md').is_file()
            assert (skill / 'references/sdk/classes/AbstractFormPlugin.md').is_file()
            assert len(list((skill / 'references/examples/plugins').rglob('*.md'))) >= 103
            assert json.loads(run('node', scripts / 'sdk-type.mjs', 'AbstractBgmdFormPlugin'))
        elif name == 'kingdee-cosmic-login':
            assert (skill / 'runtime/kingdee-observability/scripts/monitor-captcha-ocr.py').is_file()
            assert 'SESSION_VALID=False' in py('../cosmic_login.py', '--check', 'https://example.invalid', '-', expected=1)
        elif name == 'kingdee-report':
            test = (skill / 'assets/ReportTransformsTest.java').read_text(encoding='utf-8')
            assert 'detailKeys' in test and 'emptyScope' in test
            assert (skill / 'runtime/kingdee-cosmic/rules/post-check.md').is_file()
            assert (skill / 'runtime/kingdee-cosmic/scripts/scaffold_java.py').is_file()
            assert 'usage' in py('../runtime/kingdee-cosmic/scripts/cosmic-post-lint.py', '--help').lower()
        elif name == 'kingdee-sdk-helper':
            assert 'SaveServiceHelper' in py('sdk_search.py', 'SaveServiceHelper.save')
        elif name == 'kingdee-sql-and-data':
            assert json.loads(py('validate_ksql.py', 'SELECT 1'))['valid']
        elif name == 'kingdee-security-review':
            (cwd / 'review.json').write_text('{"findings":[{"evidenceSummary":"session_id=hidden-value"}]}')
            report = py('report_writer.py', '--input', 'review.json')
            assert '[redacted]' in report and 'hidden-value' not in report
            scope = {'records': [{'target': 'form', 'organization': 'one', 'subject': 'A'},
                                 {'target': 'form', 'organization': 'two', 'subject': 'B'}]}
            (cwd / 'scope.json').write_text(json.dumps(scope))
            args = ['review_scope.py', '--scope', 'scope.json', '--input', 'review.json']
            data = dict(target='form', findings=[dict(organization='one', subject='A')])
            (cwd / 'review.json').write_text(json.dumps(data))
            assert json.loads(py(*args))['result'] == 'MATCH'
            data['findings'].extend([dict(organization='two', subject='A'), dict(subject='')])
            (cwd / 'review.json').write_text(json.dumps(data))
            check = json.loads(py(*args, expected=1))
            assert check['outsideRows'] == [2] and check['missingRows'] == [3]
            (cwd / 'scope.json').write_text('{}')
            py(*args, expected=2)
        else:
            entry = {
                'kingdee-frontend-script': 'validate_frontend.py',
                'kingdee-custom-control': 'custom_control.py',
                'kingdee-cosmic': 'cosmic-post-lint.py',
                'kingdee-iscb-script': 'iscb_skill_validator.py',
                'kingdee-observability': 'analyze_logs.py',
                'kingdee-openapi-client': 'query_check.py',
                'kingdee-kcs-ops': 'kcs_ops.py',
                'kingdee-kddt': 'kddt_devtools.py',
            }[name]
            assert 'usage' in py(entry, '--help').lower()
        if name in ('kingdee-platform', 'kingdee-testing'):
            platform = skill if name == 'kingdee-platform' else skill / 'runtime/kingdee-platform'
            # Load actual helpers without opening a session or a database connection.
            run(sys.executable, '-B', '-c',
                "import sys;from pathlib import Path;sys.path.insert(0,sys.argv[1]);"
                "from environment import companion;"
                "assert all((companion(n)/f).is_file() for n,f in "
                "[(x.split(':')[0],x.split(':')[1]) for x in sys.argv[2:]])",
                platform / 'scripts/kingdee_dev',
                'kingdee-cosmic-login:platform_session.py', 'kingdee-openapi-client:scripts/query_check.py',
                'kingdee-observability:scripts/analyze_logs.py', 'kingdee-metadata-change:scripts/metadata_package_guard.py',
                'kingdee-metadata-analyzer:scripts/resolve-business-db.py')
        if name == 'kingdee-kddt':
            folder = skill / 'assets/kddt/2.3.5-GA'
            for file in json.loads((folder / 'checksums.json').read_text(encoding='utf-8'))['files']:
                assert hashlib.sha256((folder / file['path']).read_bytes()).hexdigest() == file['sha256']
        if name == 'kingdee-sql-and-data':
            event = dict(id='sample', direction='a-b', version='1', action='edit', record='one')
            row = dict(amount=4, modified='2026-01-01T00:00:00Z')
            for amount, status in [(4, 'PASS'), (5, 'BLOCK')]:
                packet = dict(kind='events', expected=[dict(event, fields=['amount'])],
                              observed=[dict(event, source=row, target=dict(row, amount=amount),
                                             mode='EVENT', status='Complete', instance='a')])
                (cwd / 'events.json').write_text(json.dumps(packet), encoding='utf-8')
                assert json.loads(py('reconcile_sync.py', 'events.json', expected=int(amount != 4)))['result'] == status
        if name == 'kingdee-kcs-ops':
            assert '--expected-sha256' in py('review_plan.py', '--help')
        if name == 'kingdee-cosmic':
            assert '--template' in py('scaffold_java.py', '--help')
            assert '--input' in py('report_writer.py', '--help')
        if name == 'kingdee-cosmic-login':
            run(sys.executable, '-B', Path(__file__).resolve().with_name('session_migration.py'), skill)
        if name in {'kingdee-cosmic', 'kingdee-cosmic-login', 'kingdee-kcs-ops', 'kingdee-observability',
                    'kingdee-openapi-client', 'kingdee-platform', 'kingdee-testing'}:
            checks = run(sys.executable, '-B', Path(__file__).resolve().with_name('tls_policy.py'), name, skill)
            if name == 'kingdee-testing':
                assert 'direct HTTP TLS verified' in checks
                print('direct HTTP TLS verified', flush=True)
            print(name, 'TLS OK', flush=True)
        print(name, 'OK', flush=True)
        shutil.rmtree(skill)
    print(sys.platform, '18 standalone skills verified')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='kd-') as tmp:
        verify(Path(tmp).resolve())
