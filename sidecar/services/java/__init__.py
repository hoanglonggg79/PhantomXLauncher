"""Stable Java API for the launcher, modpacks and diagnostics."""

from scr.versions import required_java_for_mc

from .discovery import scan_java_installations
from .installer import download_java
from .models import SUPPORTED_JAVA_MAJORS
from .probe import get_java_info, to_console_java_exe
from .resolver import resolve_java_executable

__all__ = [
    'SUPPORTED_JAVA_MAJORS', 'download_java', 'get_java_info', 'required_java_for_mc',
    'resolve_java_executable', 'scan_java_installations', 'to_console_java_exe',
]
