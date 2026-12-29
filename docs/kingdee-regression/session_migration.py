import json
from pathlib import Path
import os
import sys
from unittest.mock import patch


def legacy(root):
    sys.path.insert(0, str(root))
    import platform_session as cli
    from requests import Session

    origin = 'https://example.invalid'
    path = cli.cache_path(origin, 'dc', 'demo')
    old = Path.home() / 'legacy' / path.name
    os.environ['KINGDEE_LEGACY_SESSION_DIR'] = str(old.parent)
    assert cli.existing_path(path) == old
    os.environ['KINGDEE_CLI_SESSION_DIR'] = str(Path.home() / 'isolated')
    assert cli.existing_path(path) == path
    del os.environ['KINGDEE_CLI_SESSION_DIR']
    with Session() as fake:
        fake.cookies.set('test', 'offline', domain='example.invalid', path='/')
        cli.save_session(old, fake, 'owner')
    initial = old.read_bytes()
    with patch.object(cli.FormSession, 'open', side_effect=cli.SessionExpired()):
        assert cli.reuse(origin, 'dc', 'demo') is None and not path.exists()
    def confirm(self, *args):
        self.user_id = 'owner'
    with patch.object(cli.FormSession, 'open', confirm):
        assert cli.reuse(origin, 'dc', 'demo').user_id == 'owner'
    assert old.read_bytes() == initial
    assert json.loads(path.read_text(encoding='utf-8'))['user_id'] == 'owner'
    assert cli.existing_path(path) == path


if __name__ == '__main__':
    legacy(Path(sys.argv[1]))
