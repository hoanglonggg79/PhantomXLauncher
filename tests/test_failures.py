import asyncio
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import requests

from sidecar.services import bus, core_service, diagnostics, instances, java, marketplace, modpack, repair
from sidecar.services.tasks import TaskCancelled, TaskContext


class FailureTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.config = self.root / 'config.json'
        self.core = SimpleNamespace(CONFIG_FILE=self.config, INST_DIR=self.root / 'instances')
        class Instance(SimpleNamespace):
            def to_dict(self):
                return vars(self)

        self.core.Instance = Instance
        self.enterContext(patch.object(core_service, '_core', self.core))
        self.ctx = Mock(spec=TaskContext, cancelled=False)

    def test_bad_config_is_not_replaced_by_partial_settings(self):
        for raw in (b'{', b'[]', b'null', b'\xff'):
            self.config.write_bytes(raw)
            with self.assertRaises(core_service.ConfigError):
                core_service.save_settings({'ram': 4096})
            self.assertEqual(self.config.read_bytes(), raw)

    def test_settings_replace_failure_and_retry_keep_unknown_keys(self):
        self.config.write_text('{"legacy":42}')
        with patch('sidecar.utils.file_ops.os.replace', side_effect=OSError('disk full')):
            with self.assertRaises(core_service.ConfigError):
                core_service.save_settings({'ram': 8192})
        self.assertEqual(core_service.load_config_raw(), {'legacy': 42})
        core_service.save_settings({'ram': 4096})
        self.assertEqual(core_service.load_config_raw(), {'legacy': 42, 'ram': 4096})

    def test_external_log_filters_sequences_without_losing_version_or_accents(self):
        events = bus.EventBus()
        symbols = '\U0001f1fb\U0001f1f3\U0001f469\U0001f3fd\u200d\U0001f4bb1\ufe0f\u20e3\u26a0\ufe0f'
        with patch.object(events, '_emit') as emit:
            events.emit_log('test', f'{symbols}Lỗi #42: Java 25, MC 26.1')
        self.assertEqual(emit.call_args.args[1].message, 'Lỗi #42: Java 25, MC 26.1')

    def test_full_event_queue_keeps_completion(self):
        queue = asyncio.Queue(maxsize=1)
        queue.put_nowait('progress')
        bus.EventBus._deliver(queue, 'complete')
        self.assertEqual(queue.get_nowait(), 'complete')

    def test_invalid_report_response_is_not_success(self):
        response = Mock(status_code=200, text='not JSON')
        response.json.side_effect = ValueError('not JSON')
        with patch.object(diagnostics.requests, 'post', return_value=response):
            with self.assertRaises(RuntimeError):
                diagnostics.submit_bug_report('test', 'sample description', include_log=False)

    def test_java_cancel_does_not_retry_other_sources(self):
        from sidecar.services.java.models import DownloadSource

        sources = [DownloadSource('a', 'url1'), DownloadSource('b', 'url2')]
        with (patch.object(java.installer, 'start_task', side_effect=lambda fn, **kw: fn(self.ctx)),
              patch.object(java.installer, 'get_runtimes_dir', return_value=self.root),
              patch.object(java.installer, 'download_sources', return_value=sources),
              patch.object(java.installer, 'download_archive', side_effect=TaskCancelled) as download):
            with self.assertRaises(TaskCancelled):
                java.download_java(21)
        download.assert_called_once()

    def test_truncated_mod_preserves_existing_file(self):
        inst = SimpleNamespace(name='test', game_dir=self.root, loader='fabric', version_id='1.21')
        target = self.root / 'mods' / 'example.jar'
        target.parent.mkdir()
        target.write_bytes(b'previous')
        response = Mock(headers={'content-length': '20'})
        response.iter_content.return_value = [b'short']
        with (patch.object(instances, 'get_instance', return_value=inst),
              patch.object(marketplace._SESSION, 'get', return_value=response)):
            with self.assertRaises(OSError):
                marketplace.install_mod_task('test', target.name, 'https://example.org/mod.jar', 'Example', 'modrinth', self.ctx)
        self.assertEqual(target.read_bytes(), b'previous')
        self.assertEqual(list(target.parent.iterdir()), [target])
        response.close.assert_called_once()

    def test_programming_error_is_not_a_marketplace_network_failure(self):
        with patch.object(marketplace._SESSION, 'get', side_effect=TypeError('bug')):
            with self.assertRaises(TypeError):
                marketplace.get_modrinth_versions('test')

    def install_pack(self, optional=False):
        archive = self.root / 'pack.mrpack'
        manifest = {'dependencies': {'minecraft': '1.21.4'}, 'files': [{
            'path': 'mods/test.jar', 'downloads': ['url'],
            'env': {'client': 'optional' if optional else 'required'},
        }]}
        with zipfile.ZipFile(archive, 'w') as pack:
            pack.writestr('modrinth.index.json', json.dumps(manifest))
            pack.writestr('overrides/options.txt', 'fov:1')
            pack.writestr('overrides/config/test.json', '{}')
        with (patch.object(modpack.path_resolver, 'get_instances_dir', return_value=self.core.INST_DIR),
              patch.object(modpack, 'get_manager'), patch.object(modpack, 'serialize', return_value={}),
              patch.object(modpack, '_download_mr_file', side_effect=requests.ConnectionError('offline')),
              patch.object(repair, 'check_files')):
            return modpack.install_modpack_task(self.ctx, 'Pack', archive)

    def test_required_mod_failure_rolls_back_staging(self):
        with self.assertRaisesRegex(RuntimeError, 'mods/test.jar'):
            self.install_pack()
        self.assertEqual(list(self.core.INST_DIR.iterdir()), [])

    def test_optional_mod_failure_keeps_overrides_and_reports_count(self):
        result = self.install_pack(optional=True)
        self.assertEqual(result['failed_count'], 1)
        folder = self.core.INST_DIR / 'Pack'
        self.assertEqual(json.loads((folder / 'instance.json').read_text())['game_dir'], str(folder))
        self.assertEqual((folder / 'config/test.json').read_text(), '{}')
        self.assertEqual((folder / 'options.txt').read_text(), 'fov:1')

    def test_existing_unregistered_folder_is_preserved(self):
        world = self.core.INST_DIR / 'Pack' / 'saves' / 'world'
        world.mkdir(parents=True)
        with self.assertRaises(instances.InstanceError):
            self.install_pack()
        self.assertTrue(world.is_dir())
