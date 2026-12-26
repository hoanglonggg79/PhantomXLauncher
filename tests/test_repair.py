import hashlib
import io
import zipfile
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import requests

from sidecar.services import instances, repair
from sidecar.services.instances import installer, launcher, paths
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
        with patch.object(launcher, '_run_game') as game:
            launcher._launch(self.ctx, self.inst)
            game.assert_called_once()
        self.get.assert_not_called()

    def test_missing_asset_recovered_before_play(self):
        repair.check_files(self.ctx, self.inst)
        self.asset.unlink()
        self.get.reset_mock()
        with patch.object(launcher, '_run_game') as game:
            launcher._launch(self.ctx, self.inst)
            game.assert_called_once()
        self.assertEqual(self.asset.read_bytes(), b'panorama')
        self.assertEqual(self.get.call_count, 1)

    def test_failed_download_blocks_play_until_repaired(self):
        repair.check_files(self.ctx, self.inst)
        self.asset.unlink()
        del self.files[self.url]
        with patch.object(launcher, '_run_game') as game:
            with self.assertRaisesRegex(RuntimeError, 'HTTP 503'):
                launcher._launch(self.ctx, self.inst)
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
        with patch.object(installer, '_install_files', side_effect=TaskCancelled):
            with self.assertRaises(TaskCancelled):
                installer._install(self.ctx, self.inst)
        self.assertTrue(instances.incomplete_marker(self.inst).exists())

    def test_missing_loader_never_falls_back_to_vanilla(self):
        self.inst.loader = 'fabric'
        with patch.object(launcher, '_run_game') as game:
            with self.assertRaisesRegex(RuntimeError, 'fabric'):
                launcher._launch(self.ctx, self.inst)
            game.assert_not_called()

    def test_unreadable_metadata_offline(self):
        self.get.side_effect = requests.ConnectionError
        with self.assertRaisesRegex(RuntimeError, 'Mojang'):
            repair.check_files(self.ctx, self.inst, deep=True)

    def profile(self, loader, build, libraries):
        self.inst.loader = loader
        self.inst.loader_version = build
        prefix = loader + '-loader' if loader in ('fabric', 'quilt') else loader
        name = f'{prefix}-{build}-{self.inst.version_id}'
        folder = self.root / 'versions' / name
        folder.mkdir(parents=True)
        (folder / f'{name}.json').write_text(json.dumps(dict(
            mainClass='Main', inheritsFrom=self.inst.version_id, libraries=libraries)))

    def test_maven_loader_jar_repair_and_offline_launch(self):
        jar = io.BytesIO()
        with zipfile.ZipFile(jar, 'w') as archive:
            archive.writestr('Main.class', b'abc')
        relative = 'org/example/api/2/api-2-client.jar'
        url = 'https://repo.example/' + relative
        self.files[url] = jar.getvalue()
        for loader in ('fabric', 'quilt'):
            with self.subTest(loader=loader):
                lib = dict(name='org.example:api:2:client@jar', url='https://repo.example/')
                self.profile(loader, '0.18', [lib, lib, dict(name='a:b:2', rules=[{'action': 'disallow'}])])
                target = self.root / 'libraries' / relative
                target.unlink(missing_ok=True)
                result = repair.check_files(self.ctx, self.inst)
                self.assertEqual(result['scanned_loader_libs'], 1)
                self.assertEqual(target.read_bytes(), jar.getvalue())
                self.get.reset_mock()
                repair.check_files(self.ctx, self.inst)
                self.get.assert_not_called()
                target.write_bytes(b'broken')
                self.files[url] = b'<html>error</html>'
                with self.assertRaises(RuntimeError):
                    repair.check_files(self.ctx, self.inst, deep=True)
                self.assertEqual(target.read_bytes(), b'broken')
                self.files[url] = jar.getvalue()
                repair.check_files(self.ctx, self.inst, deep=True)
                self.assertEqual(target.read_bytes(), jar.getvalue())

    def test_forge_artifact_pinned_build_and_no_url(self):
        for loader in ('forge', 'neoforge'):
            with self.subTest(loader=loader):
                self.profile(loader, '21.4.10', [dict(name='wrong:build:1')])
                meta = dict(path='example.jar', url='explicit', size=3, sha1=hashlib.sha1(b'abc').hexdigest())
                self.files['explicit'] = b'abc'
                self.profile(loader, '21.4.1', [dict(downloads=dict(artifact=meta))])
                target = self.root / 'libraries/example.jar'
                target.parent.mkdir(exist_ok=True)
                target.write_bytes(b'bad')
                repair.check_files(self.ctx, self.inst, deep=True)
                self.assertEqual(target.read_bytes(), b'abc')
                self.profile(loader, '2', [dict(downloads=dict(artifact=dict(path='patched.jar', url='')))])
                with self.assertRaisesRegex(RuntimeError, 'Tiếp tục cài đặt'):
                    repair.check_files(self.ctx, self.inst)
                self.assertTrue(instances.incomplete_marker(self.inst).exists())

    def test_loader_native_only_classifier_extracted_for_launch_profile(self):
        jar = io.BytesIO()
        with zipfile.ZipFile(jar, 'w') as archive:
            archive.writestr('test.dll', b'native')
        self.files['native'] = jar.getvalue()
        self.profile('forge', '54.1', [dict(name='org.test:jni:1', natives={'windows': 'win'},
            downloads={'classifiers': {'win': {'url': 'native'}}})])
        with patch.object(repair, 'get_natives', return_value='win'):
            result = repair.check_files(self.ctx, self.inst, deep=True)
        self.assertTrue(result['rebuilt_natives'])
        native = self.root / 'versions' / 'forge-54.1-1.21.4' / 'natives/test.dll'
        self.assertEqual(native.read_bytes(), b'native')

    def analyze(self, content, filename='logs/latest.log'):
        path = self.root / filename
        path.parent.mkdir(exist_ok=True)
        path.write_text(content, encoding='utf-8')
        with patch.object(repair, 'get_instance', return_value=self.inst):
            return repair.analyze_latest_crash('test')

    def test_java_requirement_inside_loader_exception(self):
        result = self.analyze(
            'net.fabricmc.loader.impl.FormattedException: Game crashed\n'
            'Caused by: java.lang.UnsupportedClassVersionError: Main has been compiled by a more recent '
            'version of the Java Runtime (class file version 69.0), this version of the Java Runtime '
            'only recognizes class file versions up to 65.0')
        self.assertEqual(result['category'], 'java_mismatch')
        self.assertIn('Java 25', result['suggestion'])

    def test_normal_log_and_unknown_crash_are_distinct(self):
        normal = self.analyze('Stopping!')
        self.assertFalse(normal['has_crash'])
        self.assertEqual(normal['category'], 'none')
        crash = self.analyze('Unexpected failure', 'crash-reports/crash-test.txt')
        self.assertTrue(crash['has_crash'])
        self.assertEqual(crash['category'], 'unknown')

    def test_wrapped_class_version_and_versioned_fabric_dependency(self):
        result = self.analyze('UnsupportedClassVersionError: Main\n'
                              'compiled for class file version 69.0, runtime supports up to 65.0')
        self.assertIn('Java 25', result['suggestion'])
        result = self.analyze("Mod 'Example' (example) 1.2.3+mc1.21 requires fabric-api")
        self.assertEqual(result['category'], 'mod_conflict')

    def test_specific_mod_and_memory_errors(self):
        self.assertEqual(self.analyze("Mod 'Example' (example) requires fabric-api")['category'], 'mod_conflict')
        self.assertEqual(self.analyze('java.lang.OutOfMemoryError: Java heap space')['category'], 'oom')
        native = self.analyze('There is insufficient memory for the Java Runtime Environment to continue.')
        self.assertNotIn('OutOfMemoryError', native['matched_detail'])
        self.assertIn('giảm', native['suggestion'])

    def test_large_crash_keeps_cause_and_bounds_snippet(self):
        result = self.analyze('java.lang.OutOfMemoryError\n' + 'x' * 3000000 + 'end',
                              'crash-reports/crash-large.txt')
        self.assertEqual(result['category'], 'oom')
        self.assertLessEqual(len(result['raw_snippet']), 60000)
        self.assertLessEqual(len(result['full_log']), 60000)
        self.assertIn('OutOfMemoryError', result['raw_snippet'])
        self.assertIn('OutOfMemoryError', result['full_log'])
        self.assertTrue(result['full_log'].endswith('end'))

    def test_reset_preserves_original_on_backup_or_write_failure(self):
        options = self.root / 'options.txt'
        options.write_bytes(b'original')
        with patch.object(repair, 'get_instance', return_value=self.inst):
            with patch.object(repair.shutil, 'copy2', side_effect=PermissionError):
                with self.assertRaisesRegex(RuntimeError, 'sao lưu'):
                    repair.reset_options('test')
            self.assertEqual(options.read_bytes(), b'original')
            with patch.object(repair.file_ops, 'safe_write_text', return_value=Mock(ok=False, error='disk full')):
                with self.assertRaisesRegex(RuntimeError, 'disk full'):
                    repair.reset_options('test')
            self.assertEqual((self.root / 'options.txt.bak').read_bytes(), b'original')

    def test_cleanup_skips_recent_and_unrelated_files(self):
        folder = self.root / 'instances' / 'test'
        folder.mkdir(parents=True)
        for name in ['active.tmp', 'old.tmp_dl', 'world.tmp.backup']:
            path = folder / name
            path.touch()
            if name != 'active.tmp':
                os.utime(path, (1000000000, 1000000000))
        with patch.object(repair.path_resolver, 'get_base_dir', return_value=self.root):
            repair.clean_cache()
        self.assertEqual({p.name for p in folder.iterdir()}, {'active.tmp', 'world.tmp.backup'})

    def test_modded_java_selection_and_explicit_stop(self):
        self.inst.version_id = '26.3'
        proc = Mock(stdout=None)
        proc.poll.return_value = None
        proc.wait.return_value = 1
        def stop_on_start(message, **kwargs):
            if message.startswith('Game started'):
                instances.stop_instance('test')
        self.ctx.log.side_effect = stop_on_start
        modules = {'sidecar.services.discord_rpc': Mock(), 'sidecar.services.java': Mock()}
        java = modules['sidecar.services.java']
        java.resolve_java_executable.return_value = 'java25'
        java.get_java_info.return_value = {'major': 25}
        java.required_java_for_mc.return_value = 25
        with (patch.dict('sys.modules', modules), patch.object(launcher, 'get_manager') as manager,
              patch.object(paths, 'get_core', return_value=SimpleNamespace(INST_DIR=self.root)),
              patch.object(launcher, 'resolve_launch_version', return_value='fabric-loader-0.18-26.3'),
              patch.object(launcher, 'subprocess', Mock(Popen=Mock(return_value=proc))),
              patch.object(launcher, '_touch_last_played'), patch.object(launcher, 'serialize'),
              patch('sidecar.services.supporter.get_supporter_status', return_value={})):
            result = launcher._run_game(self.ctx, self.inst, 'player', 4096, '', 'java21')
        java.resolve_java_executable.assert_called_once_with('26.3', 'java21')
        self.assertEqual(manager.return_value.build_command.call_args.args[0], 'fabric-loader-0.18-26.3')
        self.assertEqual(manager.return_value.build_command.call_args.args[5], 'java25')
        self.assertTrue(result['stopped'])
        self.assertEqual(result['exit_code'], 1)
        self.assertFalse(instances.is_running('test'))
