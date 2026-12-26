from __future__ import annotations

import time

from loguru import logger


class DiscordPresence:
    def __init__(self, client_id: str = "1526783238406672475"):
        self.client_id = client_id
        self.client = None
        self._running = False
        self._start_time = int(time.time())

    def connect(self):
        try:
            from pypresence import Presence
            self.client = Presence(self.client_id)
            self.client.connect()
            self._running = True
            self._start_time = int(time.time())
            logger.info("Discord Rich Presence connected.")
        except Exception as e:
            logger.debug(f"Could not connect to Discord Rich Presence: {e}")
            self.client = None

    def update_presence(
        self,
        state: str,
        details: str,
        large_image: str = "icon",
        large_text: str = "PhantomX Launcher",
    ):
        if not self.client or not self._running:
            self.connect()
        if self.client and self._running:
            try:
                self.client.update(
                    state=state,
                    details=details,
                    large_image=large_image,
                    large_text=large_text,
                    start=self._start_time,
                )
            except Exception as e:
                logger.debug(f"Failed to update Discord presence: {e}")
                self._running = False
                self.client = None

    def clear(self):
        if self.client:
            try:
                self.client.clear()
            except Exception:
                logger.exception('Cannot clear Discord presence')

    def close(self):
        if self.client:
            try:
                self.client.close()
            except Exception:
                logger.exception('Cannot close Discord presence')
            self.client = None
            self._running = False
