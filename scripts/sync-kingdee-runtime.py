"""Refresh the private runtime files of independently movable Kingdee skills."""
import argparse
from pathlib import Path
import json
import re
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


# Explicit paths keep private snapshots, caches and project configuration out of the copies.
FILES = json.loads(Path(__file__).with_name('kingdee-runtime-files.json').read_text(encoding='utf-8'))


def copy_checked(src, dst, write):
    if src.resolve() != src or dst.resolve() != dst or not src.is_file():
        sys.exit(f'Unexpected source or linked path: {src.name}')
    data = src.read_bytes()
    if src.suffix in ('.md', '.py'):
        # Avoid introducing trailing blanks from older examples into new runtime files.
        cleaned = re.sub(rb'[ \t]+(?=\r?$)', b'', data, flags=re.M)
        if src.suffix == '.py' and cleaned != data:
            import ast
            if ast.dump(ast.parse(data)) != ast.dump(ast.parse(cleaned)):
                cleaned = data  # Preserve literal whitespace in the embedded source.
        data = cleaned
    if src.suffix == '.md':
        # An embedded component shares its owner's private runtime directory.
        if src.is_relative_to(ROOT / 'kingdee-platform') or src.is_relative_to(ROOT / 'kingdee-cosmic-login'):
            data = data.replace(b'runtime/kingdee-', b'../kingdee-')
        data = re.sub(rb'(\]\((?:\.\.?/)*)SKILL\.md(?=[#)])', rb'\1guide.md', data)
    if dst.is_file() and data == dst.read_bytes():
        return True
    if not write:
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(data)
    shutil.copymode(src, dst)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true', help='refresh known files, never delete extras')
    args = parser.parse_args()
    failures = []
    # Keep the transport beside each independent entry. Session modules can be imported by path.
    tls = ROOT / 'kingdee-cosmic/scripts/kingdee_tls.py'
    for skill, directory in [('testing', 'scripts'), ('kcs-ops', 'scripts'), ('openapi-client', 'scripts'), ('observability', 'scripts'),
                             ('cosmic-login', ''), ('platform', 'scripts/kingdee_dev')]:
        dst = ROOT / ('kingdee-' + skill) / directory / tls.name
        if tls.resolve() != tls or dst.resolve() != dst:
            sys.exit(f'Unexpected linked path: {dst}')
        if not dst.is_file() or tls.read_bytes() != dst.read_bytes():
            if args.write:
                shutil.copyfile(tls, dst)
            else:
                failures.append(dst)
    for name, script in [('platform', 'pc-controls.mjs'), ('metadata-change', 'kingdee-accept.py'),
                         ('metadata-analyzer', 'kingdee-accept.py')]:
        dst = ROOT / ('kingdee-' + name) / 'scripts' / script
        if not copy_checked(ROOT / 'kingdee-testing/scripts' / script, dst, args.write):
            failures.append(dst)
    sample = 'ReportTransformsTest.java'
    sample_src = ROOT.parents[1] / 'docs/kingdee-regression/kingdee-report' / sample
    sample_dst = ROOT / 'kingdee-report/assets' / sample
    if not copy_checked(sample_src, sample_dst, args.write):
        failures.append(sample_dst)
    count = 0
    for owner, dependencies in DEPS.items():
        runtime = ROOT / ('kingdee-' + owner) / 'runtime'
        expected = set()
        for name in dependencies:
            source = ROOT / ('kingdee-' + name)
            for rel in FILES[name]:
                if Path(rel).is_absolute() or '..' in Path(rel).parts or '\\' in rel:
                    sys.exit(f'Invalid runtime path: {rel}')
                src = source / rel
                dst = runtime / source.name / ('guide.md' if rel == 'SKILL.md' else rel)
                expected.add(dst)
                if not copy_checked(src, dst, args.write):
                    failures.append(dst)
        count += len(expected)
        for file in runtime.rglob('*'):
            if file.is_symlink() or (file.is_file() and file not in expected
                                     and not {'__pycache__', '.metadata_cache', '.venv'} & set(file.relative_to(runtime).parts)
                                     and file.suffix != '.class' and file.name != '.DS_Store'):
                failures.append(file)
    for path in failures:
        print('Review runtime file:', path.relative_to(ROOT), file=sys.stderr)
    print(f'{count} files checked across {len(DEPS)} standalone skills')
    return int(bool(failures))


if __name__ == '__main__':
    sys.exit(main())
