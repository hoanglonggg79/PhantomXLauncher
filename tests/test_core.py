import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, call, patch

from scr import downloads
from scr.core import Instance, MinecraftManager


class CoreTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.manager = MinecraftManager(folder.name)

    def test_independent_imports_and_legacy_entry_point(self):
        subprocess.run([sys.executable, '-c', '''
import subprocess, sys
original = subprocess.Popen.__init__
from scr.instances import Instance
from scr.legacy_workers import LaunchWorker
from scr.java_manager import JavaManagerMixin
assert 'scr.core' not in sys.modules
sys.path.insert(0, 'scr')
import core, sidecar.core_bridge
assert core.Instance is sidecar.core_bridge.Instance is Instance
assert core.LaunchWorker is LaunchWorker
assert subprocess.Popen.__init__ is original
'''], cwd=Path(__file__).resolve().parents[1], check=True)

    def test_java_probe_does_not_substitute_another_executable(self):
        with patch('scr.java_manager.subprocess.run') as run:
            self.assertIsNone(self.manager.java_version(str(self.root)))
            run.assert_not_called()
            run.return_value = Mock(returncode=0, stderr='openjdk version "25"', stdout='')
            self.assertEqual(self.manager.java_version(sys.executable), 25)

    def test_partial_mod_does_not_overwrite_existing_jar(self):
        dest = self.root / 'example.jar'
        dest.write_bytes(b'original')
        with patch.object(MinecraftManager, '_session', MagicMock()) as session:
            response = session.get.return_value.__enter__.return_value
            response.headers = {'content-length': '20'}
            response.iter_content.return_value = [b'partial']
            self.assertFalse(self.manager.download_mod('url', dest.name, self.root))
        self.assertEqual(dest.read_bytes(), b'original')
        self.assertEqual(list(self.root.iterdir()), [dest])

    def test_java_status_uses_configured_runtime_for_all_fields(self):
        from sidecar.api.minecraft import java_status
        with (patch('sidecar.services.core_service.load_config_raw', return_value={'java_path': sys.executable}),
              patch('sidecar.services.core_service.get_manager', return_value=self.manager),
              patch('sidecar.services.java.scan_java_installations', return_value=[]),
              patch.object(self.manager, 'find_java', return_value='system-java'),
              patch.object(self.manager, 'java_version', side_effect=lambda path: 25 if path == sys.executable else 17)):
            status = java_status('26.1')
        self.assertEqual((status['path'], status['major']), (sys.executable, 25))
        self.assertIn('Java 25', status['message'])

    def test_busy_instance_and_failed_rename_keep_original_directory(self):
        from sidecar.services import instances
        inst = Instance('original', '1.21', game_dir=str(self.root / 'original'))
        inst.save()
        core = Mock(INST_DIR=self.root, Instance=Instance)
        with (patch.object(instances.paths, 'get_core', return_value=core),
              patch.object(instances.repository, 'get_core', return_value=core)):
            with instances.preparation(inst):
                with self.assertRaises(instances.InstanceError):
                    instances.delete_instance('original')
                with self.assertRaises(instances.InstanceError):
                    instances.update_instance('original', 'other')
            with patch.object(instances.operations, 'save_instance', side_effect=OSError('disk full')):
                with self.assertRaisesRegex(instances.InstanceError, 'disk full'):
                    instances.update_instance('original', 'other')
            self.assertEqual(instances.get_instance('original').name, 'original')
            self.assertFalse((self.root / 'other').exists())

    def test_neoforge_retry_keeps_selected_java(self):
        with patch('scr.loaders.mcll.neoforge', None, create=True), \
             patch('minecraft_launcher_lib.mod_loader.get_mod_loader') as get, \
             patch('scr.loaders.time.sleep'):
            install = get.return_value.install
            install.side_effect = [PermissionError(), 'installed']
            self.assertTrue(self.manager.install_neoforge('1.21.4', '21.4.1', 'game', 'jdk'))
            expected = call('1.21.4', 'game', loader_version='21.4.1', java='jdk')
            self.assertEqual(install.call_args_list, [expected, expected])

    def test_fabric_rejects_other_build_and_empty_folder(self):
        inst = Instance('test', '1.21', 'fabric', '0.16.1', str(self.root))
        for build in ['0.16.10', '0.16.1']:
            name = f'fabric-loader-{build}-1.21'
            folder = self.root / 'versions' / name
            folder.mkdir(parents=True)
            if build != inst.loader_version:
                (folder / f'{name}.json').write_text('{"mainClass":"test"}')
        self.assertFalse(self.manager.is_loader_installed(inst))
        with patch('scr.loaders.mcll.fabric.install_fabric'):
            self.assertFalse(self.manager.install_fabric('1.21', '0.16.1', str(self.root)))

    def test_version_metadata_retries_wrong_id_and_preserves_legacy_source(self):
        legacy = downloads.MOJANG_MANIFEST_SOURCES[-1]
        self.assertEqual(downloads._manifest_source_chain(legacy)[-1], legacy)
        manifest = {'versions': [{'id': '1.21', 'url': 'primary'}]}
        with patch.object(downloads, '_fetch_manifest', return_value=manifest), \
             patch.object(downloads, '_get_with_source_chain') as fetch:
            fetch.return_value.json.side_effect = [{'id': '1.21.1'}, {'id': '1.21'}]
            path = downloads.ensure_version_json('1.21', str(self.root))
        self.assertEqual(json.loads(path.read_text())['id'], '1.21')

    def test_instance_save_failure_keeps_previous_metadata(self):
        inst = Instance('test', '1.21', game_dir=str(self.root))
        inst.save()
        inst.name = 'new'
        with patch('sidecar.utils.file_ops.os.replace', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                inst.save()
        self.assertEqual(Instance.load(inst.config_path).name, 'test')
        self.assertEqual(list(self.root.iterdir()), [inst.config_path])

    def test_invalid_instance_does_not_hide_older_valid_instance(self):
        from sidecar.services import instances

        for name, data in [('broken', {}), ('old', {'name': 'old', 'version_id': '1.20.4'})]:
            folder = self.root / name
            folder.mkdir()
            (folder / 'instance.json').write_text(json.dumps(data))
        core = Mock(INST_DIR=self.root, Instance=Instance)
        with patch.object(instances.repository, 'get_core', return_value=core), \
             patch.object(instances.serialization, 'get_manager', return_value=self.manager):
            items = instances.list_instances()
        self.assertEqual([item['name'] for item in items], ['old'])
        self.assertEqual(items[0]['loader'], 'vanilla')
        self.assertEqual(Path(items[0]['game_dir']).resolve(), (self.root / 'old').resolve())
