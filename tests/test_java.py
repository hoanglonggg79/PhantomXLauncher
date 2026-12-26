import hashlib
import io
import os
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

import requests

from sidecar.api import java as routes
from sidecar.services import java
from sidecar.services.java import discovery, installer, probe, resolver, sources
from sidecar.services.java.models import DownloadSource
from sidecar.services.tasks import TaskCancelled, TaskContext


def runtime_zip(prefix='jdk-21/'):
    data = io.BytesIO()
    with zipfile.ZipFile(data, 'w') as archive:
        archive.writestr(prefix + 'bin/java.exe', b'new')
        archive.writestr(prefix + 'lib/modules', b'modules')
    return data.getvalue()


def response(data):
    result = requests.Response()
    result.status_code = 200
    result._content = data
    result._content_consumed = True
    result.headers['Content-Length'] = str(len(data))
    return result


class JavaSelectionTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_probe_legacy_modern_and_failed_commands(self):
        with patch.object(probe.subprocess, 'run') as run:
            for version, expected in [('1.8.0_442', 8), ('17.0.12', 17), ('25-ea', 25)]:
                line = f'openjdk version "{version}"'
                run.return_value = subprocess.CompletedProcess(
                    [], 0, line + '\n64-Bit Server VM', 'Picked up JAVA_TOOL_OPTIONS: -Dlabel="Java version 11"'
                )
                info = java.get_java_info(self.root / 'javaw.exe')
                self.assertEqual(info['major'], expected)
                self.assertEqual(info['version_string'], line)
                self.assertEqual(info['arch'], 'x64')
                self.assertEqual(run.call_args.args[0], [str(self.root / 'java.exe'), '-version'])
            run.return_value = subprocess.CompletedProcess([], 1, '', 'java version "21"')
            self.assertIsNone(java.get_java_info('java.exe'))

    def test_scan_probes_once_and_ignores_unpublished_runtimes(self):
        for directory in ['jre-21', '.jre-21-work/candidate', '.jre-21-work.previous']:
            folder = self.root / directory / 'bin'
            folder.mkdir(parents=True)
            (folder / 'java.exe').touch()
        home = self.root / 'jre-21'
        exe = home / 'bin/java.exe'
        with (patch.dict(os.environ, {'JAVA_HOME': str(home)}),
              patch.object(discovery, 'which', return_value=str(exe)),
              patch.object(discovery, '_registry_homes', return_value=[home]),
              patch.object(discovery, '_SCAN_ROOTS', [str(home)]),
              patch.object(discovery, 'get_runtimes_dir', return_value=self.root),
              patch.object(discovery, 'get_java_info', return_value={'path': str(exe), 'major': 21}) as get):
            result = routes.list_java_installs()
        get.assert_called_once_with(exe)
        self.assertEqual(result['count'], 1)
        self.assertEqual(result['installs'][0]['source'], 'env_java_home')

    def test_resolver_checks_pinned_and_managed_versions_before_ranking(self):
        pinned = self.root / 'java.exe'
        pinned.touch()
        managed = self.root / 'jre-21/bin/java.exe'
        managed.parent.mkdir(parents=True)
        managed.touch()
        installs = [{'major': major, 'path': str(major)} for major in (25, 17, 22)]
        with (patch.object(resolver, 'get_runtimes_dir', return_value=self.root),
              patch.object(resolver, 'get_java_info') as get,
              patch.object(resolver, 'scan_java_installations', return_value=installs) as scan):
            get.side_effect = [{'major': 25}, {'major': 17}, {'major': 21}, None, {'major': 17}]
            self.assertEqual(java.resolve_java_executable('1.21', str(pinned)), str(pinned))
            self.assertEqual(java.resolve_java_executable('1.21', str(pinned)), str(managed))
            scan.assert_not_called()
            self.assertEqual(java.resolve_java_executable('1.21', str(pinned)), '22')
            self.assertEqual(java.resolve_java_executable('26.1'), '25')
            self.assertEqual(java.resolve_java_executable(), '25')

    def test_microsoft_fallback_needs_no_adoptium_metadata(self):
        with patch.object(sources.requests, 'get', side_effect=requests.Timeout):
            options = sources.download_sources(21, Mock())
        self.assertEqual(len(options), 1)
        self.assertIn('microsoft-jdk-21', options[0].url)

    def test_only_matching_archives_inherit_adoptium_checksum(self):
        metadata = response(b'[{"binary":{"package":{"name":"jre.zip","link":"https://example.org/jre.zip",'
                            b'"size":42,"checksum":"abc"}}}]')
        with patch.object(sources.requests, 'get', return_value=metadata):
            options = sources.download_sources(21, Mock())
        self.assertGreater(len(options), 2)
        for option in options[:-1]:
            self.assertEqual((option.size, option.sha256), (42, 'abc'))
        self.assertEqual((options[-1].size, options[-1].sha256), (0, ''))


class JavaInstallerTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.dest = self.root / 'jre-21'
        self.exe = self.dest / 'bin/java.exe'
        self.exe.parent.mkdir(parents=True)
        self.exe.write_bytes(b'old')
        self.ctx = Mock(spec=TaskContext)
        self.enterContext(patch.object(installer, 'get_runtimes_dir', return_value=self.root))
        self.sources = self.enterContext(patch.object(installer, 'download_sources'))
        self.sources.return_value = [DownloadSource('official', 'url')]
        self.get = self.enterContext(patch('sidecar.services.java.downloader.requests.get'))
        self.get.return_value = response(runtime_zip())
        self.probe = self.enterContext(patch.object(installer, 'get_java_info'))
        self.probe.return_value = {'major': 21, 'version_string': 'java version "21"'}
        self.save = self.enterContext(patch.object(installer, 'save_settings', side_effect=lambda patch: patch))

    def assert_preserved(self):
        self.assertEqual(self.exe.read_bytes(), b'old')
        self.assertEqual(list(self.root.iterdir()), [self.dest])

    def test_bad_archives_and_wrong_java_do_not_replace_runtime(self):
        valid = runtime_zip()
        for data, size, checksum in [(b'not a zip', 0, ''), (valid, len(valid) + 1, ''),
                                     (valid, 0, '0' * 64), (valid, 0, '')]:
            with self.subTest(size=size, checksum=checksum, length=len(data)):
                self.get.return_value = response(data)
                self.sources.return_value = [DownloadSource('test', 'url', size, checksum)]
                self.probe.return_value = {'major': 17}
                with self.assertRaises(RuntimeError):
                    installer._install(21, self.ctx)
                self.assert_preserved()
        self.probe.assert_called_once()
        self.save.assert_not_called()

    def test_retry_with_flat_zip_then_activate_verified_runtime(self):
        data = runtime_zip('')
        self.sources.return_value = [DownloadSource('bad', 'first'),
                                     DownloadSource('good', 'second', len(data), hashlib.sha256(data).hexdigest())]
        self.get.side_effect = [response(b'invalid'), response(data)]

        def verify(path):
            self.assertEqual(self.exe.read_bytes(), b'old')
            self.assertEqual(path.read_bytes(), b'new')
            return {'major': 21, 'version_string': 'Java 21'}

        self.probe.side_effect = verify
        result = installer._install(21, self.ctx)
        self.assertEqual(self.exe.read_bytes(), b'new')
        self.assertEqual(result['settings']['java_path'], str(self.exe))
        self.assertEqual(result['path'], str(self.exe))
        self.assertEqual(list(self.root.iterdir()), [self.dest])

    def test_corrupt_deflate_stream_retries_next_source(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('bin/java.exe', b'broken')
        damaged = bytearray(data.getvalue())
        # Set the reserved DEFLATE block type after the local file header and filename.
        damaged[30 + len('bin/java.exe')] |= 6
        self.sources.return_value = [DownloadSource('bad', 'first'), DownloadSource('good', 'second')]
        self.get.side_effect = [response(bytes(damaged)), response(runtime_zip())]
        installer._install(21, self.ctx)
        self.assertEqual(self.exe.read_bytes(), b'new')
        self.probe.assert_called_once()

    def test_save_failure_rolls_back_existing_runtime(self):
        self.save.side_effect = OSError('disk full')
        with self.assertRaisesRegex(OSError, 'disk full'):
            installer._install(21, self.ctx)
        self.assert_preserved()

    def test_cancel_after_swap_restores_previous_runtime(self):
        def cancel_after_swap():
            if self.exe.read_bytes() == b'new':
                raise TaskCancelled()

        self.ctx.check_cancelled.side_effect = cancel_after_swap
        with self.assertRaises(TaskCancelled):
            installer._install(21, self.ctx)
        self.save.assert_not_called()
        self.assert_preserved()

    def test_concurrent_install_of_same_major_is_rejected(self):
        def nested_install(*args, **kwargs):
            with self.assertRaisesRegex(RuntimeError, 'Java 21'):
                installer._install(21, self.ctx)
            return response(runtime_zip())

        self.get.side_effect = nested_install
        installer._install(21, self.ctx)
        self.get.assert_called_once()
        self.save.assert_called_once()
