import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import requests

from sidecar.services import instances, repair
from sidecar.services.tasks import TaskCancelled, TaskContext


class RepairTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.inst = SimpleNamespace(game_dir=tmp.name, version_id='1.21.4', name='test', loader='vanilla')
        self.ctx = Mock(spec=TaskContext)
        self.files = {}

        def file(url, content, **extra):
            self.files[url] = content
            return dict(url=url, size=len(content), sha1=hashlib.sha1(content).hexdigest(), **extra)

        content = b'panorama'
        h = hashlib.sha1(content).hexdigest()
        self.asset = self.root / 'assets' / 'objects' / h[:2] / h
        self.url = f'{repair.ASSETS_BASE}/{h[:2]}/{h}'
        self.files[self.url] = content
        obj = dict(hash=h, size=len(content))
        index = json.dumps({'objects': {'panorama.png': obj, 'alias.png': obj}}).encode()
        version = dict(id='1.21.4', downloads={'client': file('client', b'jar')},
                       libraries=[{'downloads': {'artifact': file('lib', b'lib', path='lib.jar')}}],
                       assetIndex=file('index', index, id='19'))
        info = file('version', json.dumps(version).encode(), id='1.21.4')
        self.files[repair.MOJANG_MANIFEST] = json.dumps({'versions': [info]}).encode()
        get = patch.object(repair.requests, 'get', side_effect=self.response)
        self.get = get.start()
        self.addCleanup(get.stop)
        sleep = patch.object(repair.time, 'sleep')
        sleep.start()
        self.addCleanup(sleep.stop)

    def response(self, url, **kwargs):
        response = requests.Response()
        response.status_code = 200 if url in self.files else 503
        response._content = self.files.get(url, b'')
        response._content_consumed = True
        return response

    def test_one_pass_and_offline_launch(self):
        result = repair.check_files(self.ctx, self.inst, deep=True)
        self.assertEqual(result['restored'], 5)
        self.assertEqual(self.asset.read_bytes(), b'panorama')
        self.assertEqual((self.root / 'libraries/lib.jar').read_bytes(), b'lib')
        self.get.reset_mock()
        with patch.object(instances, '_run_game') as game:
            instances._launch(self.ctx, self.inst)
            game.assert_called_once()
        self.get.assert_not_called()

    def test_missing_asset_recovered_before_play(self):
        repair.check_files(self.ctx, self.inst)
        self.asset.unlink()
        self.get.reset_mock()
        with patch.object(instances, '_run_game') as game:
            instances._launch(self.ctx, self.inst)
            game.assert_called_once()
        self.assertEqual(self.asset.read_bytes(), b'panorama')
        self.assertEqual(self.get.call_count, 1)

    def test_failed_download_blocks_play_until_repaired(self):
        repair.check_files(self.ctx, self.inst)
        self.asset.unlink()
        del self.files[self.url]
        with patch.object(instances, '_run_game') as game:
            with self.assertRaisesRegex(RuntimeError, 'HTTP 503'):
                instances._launch(self.ctx, self.inst)
            game.assert_not_called()
        self.assertTrue(instances.incomplete_marker(self.inst).exists())
        self.files[self.url] = b'panorama'
        repair.check_files(self.ctx, self.inst, deep=True)
        self.assertFalse(instances.incomplete_marker(self.inst).exists())

    def test_same_size_corruption_and_bad_replacement(self):
        repair.check_files(self.ctx, self.inst)
        self.asset.write_bytes(b'12345678')
        self.files[self.url] = b'bad hash'
        with self.assertRaisesRegex(RuntimeError, 'SHA-1'):
            repair.check_files(self.ctx, self.inst, deep=True)
        self.assertEqual(self.asset.read_bytes(), b'12345678')
        self.assertEqual(list(self.asset.parent.iterdir()), [self.asset])
        self.files[self.url] = b'panorama'
        self.assertEqual(repair.check_files(self.ctx, self.inst, deep=True)['restored'], 1)

    def test_cancelled_install_cannot_look_complete(self):
        with patch.object(instances, '_install_files', side_effect=TaskCancelled):
            with self.assertRaises(TaskCancelled):
                instances._install(self.ctx, self.inst)
        self.assertTrue(instances.incomplete_marker(self.inst).exists())

    def test_missing_loader_never_falls_back_to_vanilla(self):
        self.inst.loader = 'fabric'
        with patch.object(instances, '_run_game') as game:
            with self.assertRaisesRegex(RuntimeError, 'fabric'):
                instances._launch(self.ctx, self.inst)
            game.assert_not_called()

    def test_unreadable_metadata_offline(self):
        self.get.side_effect = requests.ConnectionError
        with self.assertRaisesRegex(RuntimeError, 'Mojang'):
            repair.check_files(self.ctx, self.inst, deep=True)
