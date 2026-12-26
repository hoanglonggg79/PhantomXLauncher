"""Public instance service used by the API, repair, mods and Marketplace."""

from scr.versions import resolve_launch_version

from .errors import InstanceError
from .installer import LOADERS, create_instance, install_instance
from .launcher import launch_instance, stop_instance
from .operations import clone_instance, delete_instance, update_instance
from .paths import (
    CONFIG_NAME, assert_inside_instances, incomplete_marker, instance_path,
    instances_root, open_instance_folder, require_instance_dir, validate_name,
)
from .process_registry import is_running, preparation
from .repository import get_instance, list_instances, save_instance
from .serialization import serialize

__all__ = [
    'CONFIG_NAME', 'LOADERS', 'InstanceError', 'assert_inside_instances',
    'clone_instance', 'create_instance', 'delete_instance', 'get_instance',
    'incomplete_marker', 'install_instance', 'instance_path', 'instances_root',
    'is_running', 'launch_instance', 'list_instances', 'open_instance_folder',
    'preparation', 'require_instance_dir', 'resolve_launch_version', 'save_instance',
    'serialize', 'stop_instance', 'update_instance', 'validate_name',
]
