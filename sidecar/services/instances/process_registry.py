"""Coordinate filesystem operations and live game processes within this sidecar."""

from __future__ import annotations

import os
import subprocess
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

from loguru import logger

from .errors import InstanceError


@dataclass
class GameProcess:
    process: subprocess.Popen
    stopped: bool = False


class ProcessRegistry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._games: dict[str, GameProcess] = {}
        self._busy: set[str] = set()

    @contextmanager
    def exclusive(self, *targets: tuple[str, str | Path]) -> Iterator[None]:
        """Reserve all source/destination directories atomically, without waiting."""
        keys = {os.path.normcase(str(Path(path).resolve())): name for name, path in targets}
        with self._lock:
            for key, name in keys.items():
                if key in self._busy or os.path.normcase(name) in self._games:
                    raise InstanceError(f"'{name}' đang chạy hoặc đang được xử lý.", status=409)
            self._busy.update(keys)
        try:
            yield
        finally:
            with self._lock:
                self._busy.difference_update(keys)

    def is_running(self, name: str) -> bool:
        with self._lock:
            game = self._games.get(os.path.normcase(name))
            return game is not None and game.process.poll() is None

    @contextmanager
    def track(self, name: str, process: subprocess.Popen) -> Iterator[GameProcess]:
        """The launch worker owns the directory reservation until the game exits."""
        key = os.path.normcase(name)
        game = GameProcess(process)
        with self._lock:
            if key in self._games:
                raise InstanceError(f"'{name}' is already running", status=409)
            self._games[key] = game
        try:
            yield game
        except BaseException:
            # A broken log reader must not leave a live game outside the registry.
            if process.poll() is None:
                self.stop(name)
            raise
        finally:
            with self._lock:
                del self._games[key]

    def stop(self, name: str) -> None:
        with self._lock:
            game = self._games.get(os.path.normcase(name))
            if game is None or game.process.poll() is not None:
                raise InstanceError(f"'{name}' is not running")
            proc = game.process
            if not game.stopped:
                proc.terminate()
                game.stopped = True

        # Waiting under the lock would block other instances and launch cleanup.
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            logger.warning(f"Game process for {name} force-killed")


registry = ProcessRegistry()


def is_running(name: str) -> bool:
    return registry.is_running(name)


def preparation(inst, *destinations: tuple[str, Path]):
    return registry.exclusive((inst.name, inst.game_dir), *destinations)
