"""Refresh the private runtime files of independently movable Kingdee skills."""
import argparse
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1] / 'skills' / 'kingdee'
PLATFORM = ('cosmic-login', 'metadata-analyzer', 'metadata-change', 'openapi-client', 'observability')
DEPS = {
    'testing': ('platform', *PLATFORM),
    'platform': PLATFORM,
    'cosmic-login': ('observability',),
    'report': ('cosmic',),
}


def payload(name):
    source = ROOT / ('kingdee-' + name)
    if name == 'cosmic-login':
        return ['cosmic_login.py', 'platform_session.py', 'kingdee_tls.py']
    if name == 'cosmic':
        # The report checks need the Java parser and lint rules, not the project configuration.
        return ['requirements.txt', 'scripts/cosmic-post-lint.py', 'scripts/cosmic-post-check.py',
                'scripts/script_utils.py', 'references/rules/a-layer-rules.json',
                *[p.relative_to(source).as_posix() for p in (source/'scripts/lint').rglob('*.py')],
                *['scripts/scan/' + p.name for p in (source/'scripts/scan').iterdir()
                  if p.suffix in {'.java', '.jar', '.py'}]]
    folders = ['scripts', 'scripts/kingdee_dev'] if name == 'platform' else ['scripts']
    files = []
    for folder in folders:
        for item in (source / folder).iterdir():
            if (item.suffix in {'.py', '.mjs'} or item.name == 'requirements.txt') and not (
                item.name.startswith(('.', 'test_')) or item.name.endswith('.test.mjs')
            ):
                files.append(folder + '/' + item.name)
    if name == 'platform':
        files += [p.relative_to(source).as_posix() for p in (source/'references').glob('*.md')]
    if name == 'metadata-analyzer':
        files.append('scripts/cfr-0.152.jar')
    if name == 'observability':
        files.append('requirements.txt')
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true', help='refresh known files, never delete extras')
    args = parser.parse_args()
    failures = []
    # Keep the transport beside each independent entry. Session modules can be imported by path.
    tls = ROOT / 'kingdee-cosmic/scripts/kingdee_tls.py'
    for skill, directory in [('kcs-ops', 'scripts'), ('openapi-client', 'scripts'), ('observability', 'scripts'),
                             ('cosmic-login', ''), ('platform', 'scripts/kingdee_dev')]:
        dst = ROOT / ('kingdee-' + skill) / directory / tls.name
        if tls.resolve() != tls or dst.resolve() != dst:
            sys.exit(f'Unexpected linked path: {dst}')
        if not dst.is_file() or tls.read_bytes() != dst.read_bytes():
            if args.write:
                shutil.copyfile(tls, dst)
            else:
                failures.append(dst)
    count = 0
    for owner, dependencies in DEPS.items():
        runtime = ROOT / ('kingdee-' + owner) / 'runtime'
        expected = set()
        for name in dependencies:
            source = ROOT / ('kingdee-' + name)
            for rel in sorted(payload(name)):
                src = source / rel
                dst = runtime / source.name / rel
                if src.resolve() != src or dst.resolve() != dst or not src.is_file():
                    sys.exit(f'Unexpected source or linked path: {name}/{rel}')
                expected.add(dst)
                if not dst.is_file() or src.read_bytes() != dst.read_bytes():
                    if args.write:
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(src, dst)
                    else:
                        failures.append(dst)
        count += len(expected)
        for file in runtime.rglob('*'):
            if file.is_symlink() or (file.is_file() and file not in expected
                                     and '__pycache__' not in file.parts and file.name != '.DS_Store'):
                failures.append(file)
    for path in failures:
        print('Review runtime file:', path.relative_to(ROOT), file=sys.stderr)
    print(f'{count} files checked across {len(DEPS)} standalone skills')
    return int(bool(failures))


if __name__ == '__main__':
    sys.exit(main())
