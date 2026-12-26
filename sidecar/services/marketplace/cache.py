from __future__ import annotations

import threading
import time
from collections import OrderedDict
from typing import Any, Dict, Optional

PROJECT_CACHE_TTL = 300
MAX_CACHED_PROJECTS = 128
_project_cache: OrderedDict[str, tuple[float, Dict[str, Any]]] = OrderedDict()
_project_cache_lock = threading.Lock()


def get_cached_project(key: str) -> Optional[Dict[str, Any]]:
    with _project_cache_lock:
        entry = _project_cache.get(key)
        if entry is None:
            return None
        stored_at, value = entry
        if time.monotonic() - stored_at >= PROJECT_CACHE_TTL:
            _project_cache.pop(key, None)
            return None
        return value


def cache_project(key: str, value: Dict[str, Any]) -> None:
    if "error" in value:
        return
    with _project_cache_lock:
        _project_cache[key] = (time.monotonic(), value)
        _project_cache.move_to_end(key)
        while len(_project_cache) > MAX_CACHED_PROJECTS:
            _project_cache.popitem(last=False)


def clear_project_cache() -> None:
    with _project_cache_lock:
        _project_cache.clear()
