import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from scr.instances import Instance
from sidecar.services import instances
from sidecar.services.instances import installer, launcher, operations, paths, repository, serialization
from sidecar.services.instances.process_registry import ProcessRegistry
from sidecar.services.tasks import TaskCancelled


class ProcessRegistryTests(unittest.TestCase):
    def setUp(self):
        self.registry = ProcessRegistry()

    def test_conflict_reserves_neither_source_nor_unrelated_directory(self):
        with self.registry.exclusive(('dest', 'dest')):
            with self.assertRaises(instances.InstanceError) as error:
                with self.registry.exclusive(('src', 'src'), ('alias', 'dest/./')):
                    self.fail('overlapping reservation accepted')
            self.assertEqual(error.exception.status, 409)
            with self.registry.exclusive(('src', 'src')):
                self.assertFalse(self.registry.is_running('src'))

    def test_stop_timeout_and_relaunch_do_not_share_stop_state(self):
        proc = Mock()
        proc.poll.return_value = None
        proc.wait.side_effect = [subprocess.TimeoutExpired('java', 5), 1]
        with self.registry.track('game', proc) as game:
            self.registry.stop('game')
            self.assertTrue(game.stopped)
            proc.kill.assert_called_once()
        with self.registry.track('game', Mock()) as next_game:
            self.assertFalse(next_game.stopped)

    def test_failed_monitor_reaps_child_and_releases_registry(self):
        proc = Mock()
        proc.poll.return_value = None
        with self.assertRaisesRegex(OSError, 'log failed'):
            with self.registry.track('game', proc):
                self.assertTrue(self.registry.is_running('game'))
                raise OSError('log failed')
        proc.terminate.assert_called_once()
        proc.wait.assert_called_once_with(timeout=5)
        self.assertFalse(self.registry.is_running('game'))


class InstanceServiceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        core = SimpleNamespace(INST_DIR=self.root, Instance=Instance)
        for module in (paths, repository, installer, operations):
            self.enterContext(patch.object(module, 'get_core', return_value=core))
        self.enterContext(patch.object(serialization, 'get_manager')).return_value.is_version_installed.return_value = False
        self.inst = Instance('original', '1.21', game_dir=str(self.root / 'original'))
        self.inst.save()

    def test_windows_aliases_cannot_be_used_as_distinct_instances(self):
        for name in ('original.', 'CON', 'aux.txt', 'LPT1.world'):
            with self.subTest(name=name), self.assertRaises(instances.InstanceError):
                instances.validate_name(name)
        self.assertEqual(instances.validate_name('Console.1'), 'Console.1')

    def test_copied_config_uses_its_own_directory_for_edits(self):
        copy = self.root / 'copy'
        copy.mkdir()
        (copy / 'instance.json').write_bytes(self.inst.config_path.read_bytes())
        self.assertEqual({item['name'] for item in instances.list_instances()}, {'original', 'copy'})
        instances.update_instance('copy', notes='independent')
        self.assertEqual(instances.get_instance('copy').notes, 'independent')
        self.assertEqual(instances.get_instance('original').notes, '')

    def test_queued_tasks_reject_replacement_with_same_name_and_version(self):
        with (patch.object(operations, 'start_task') as task,
              patch.object(installer, 'start_task', task), patch.object(launcher, 'start_task', task),
              patch.object(launcher, 'load_settings', return_value={})):
            instances.delete_instance('original', delete_files=True)
            instances.clone_instance('original', 'copy')
            instances.install_instance('original')
            instances.launch_instance('original')
        instances.update_instance('original', 'moved')
        self.inst.created_at = 'replacement'
        self.inst.save()
        for call in task.call_args_list:
            with self.assertRaises(instances.InstanceError) as error:
                call.args[0](Mock())
            self.assertEqual(error.exception.status, 409)
        self.assertTrue(self.inst.config_path.exists())
        self.assertFalse((self.root / 'copy').exists())

    def test_interrupted_delete_remains_listed_and_can_be_retried(self):
        (self.inst.instance_dir / 'a.txt').touch()
        (self.inst.instance_dir / 'b.txt').touch()
        ctx = Mock()
        ctx.check_cancelled.side_effect = [None, None, TaskCancelled]
        with patch.object(operations, 'start_task', side_effect=lambda fn, **kw: fn(ctx)):
            with self.assertRaises(TaskCancelled):
                instances.delete_instance('original', delete_files=True)
            self.assertFalse((self.inst.instance_dir / 'a.txt').exists())
            self.assertEqual(instances.get_instance('original').name, 'original')
            ctx.check_cancelled.side_effect = None
            instances.delete_instance('original', delete_files=True)
        self.assertFalse(self.inst.instance_dir.exists())

    def test_busy_destination_blocks_create_clone_and_rename(self):
        dest = Instance('copy', '1.21', game_dir=str(self.root / 'copy'))
        with instances.preparation(dest), patch.object(operations, 'start_task', side_effect=lambda fn, **kw: fn(Mock())):
            for action in (lambda: instances.create_instance('copy', '1.21'),
                           lambda: instances.clone_instance('original', 'copy'),
                           lambda: instances.update_instance('original', 'copy')):
                with self.assertRaises(instances.InstanceError) as error:
                    action()
                self.assertEqual(error.exception.status, 409)
        self.assertFalse(dest.instance_dir.exists())
        self.assertTrue(self.inst.config_path.exists())

    def test_cancelled_clone_rolls_back_and_retry_respects_copy_flags(self):
        self.inst.mods_dir.mkdir()
        (self.inst.mods_dir / 'example.jar').touch()
        (self.inst.instance_dir / 'options.txt').write_text('settings')
        ctx = Mock()
        ctx.check_cancelled.side_effect = TaskCancelled
        with patch.object(operations, 'start_task', side_effect=lambda fn, **kw: fn(ctx)):
            with self.assertRaises(TaskCancelled):
                instances.clone_instance('original', 'copy')
            self.assertFalse((self.root / 'copy').exists())
            ctx.check_cancelled.side_effect = None
            instances.clone_instance('original', 'copy', copy_mods=False)
        copy = instances.get_instance('copy')
        self.assertFalse(copy.mods_dir.exists())
        self.assertEqual((copy.instance_dir / 'options.txt').read_text(), 'settings')

    def test_queued_install_and_launch_do_not_recreate_renamed_directory(self):
        with (patch.object(installer, 'start_task') as install,
              patch.object(launcher, 'start_task') as launch,
              patch.object(launcher, 'load_settings', return_value={})):
            instances.install_instance('original')
            instances.launch_instance('original')
        instances.update_instance('original', 'renamed')
        for worker in (install, launch):
            with self.assertRaises(instances.InstanceError):
                worker.call_args.args[0](Mock())
        self.assertFalse(self.inst.instance_dir.exists())
        self.assertEqual(instances.get_instance('renamed').name, 'renamed')

    def test_create_and_install_reloads_latest_metadata_under_reservation(self):
        with patch.object(installer, 'start_task', return_value='task') as task:
            result = instances.create_instance('fresh', '1.21')
        self.assertEqual(result['task_id'], 'task')
        instances.update_instance('fresh', notes='changed')

        def install(ctx, inst):
            self.assertEqual(inst.notes, 'changed')
            with self.assertRaises(instances.InstanceError):
                instances.delete_instance('fresh')

        with patch.object(installer, '_install_files', side_effect=install) as worker:
            task.call_args.args[0](Mock())
            worker.assert_called_once()
        instances.delete_instance('fresh')
        self.assertTrue((self.root / 'fresh').is_dir())
        self.assertFalse((self.root / 'fresh' / 'instance.json').exists())
