import asyncio
import json
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from sidecar.api import events
from sidecar.services.bus import EventBus


class TaskStreamTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.bus = EventBus()
        self.bus.bind_loop(asyncio.get_running_loop())
        self.enterContext(patch.object(events, 'get_event_bus', return_value=self.bus))
        self.task = self.bus.create_task()

    async def stream(self):
        stream = (await events.stream_task_events(self.task)).body_iterator
        self.addAsyncCleanup(stream.aclose)
        return stream

    async def read(self, stream):
        return json.loads((await asyncio.wait_for(anext(stream), 1))['data'])

    async def test_completion_during_disconnect_is_replayed_even_after_consumption(self):
        first = await self.stream()
        self.bus.emit_progress(self.task, 1, 2, 'working')
        self.assertEqual((await self.read(first))['type'], 'progress')
        await first.aclose()
        self.bus.emit_complete(self.task, True, {'exit_code': 0})
        await asyncio.sleep(0)
        for _ in range(2):
            stream = await self.stream()
            event = await self.read(stream)
            self.assertEqual(event['type'], 'complete')
            self.assertEqual(event['result'], {'exit_code': 0})
            await stream.aclose()
        self.assertNotIn(self.task, self.bus.active_tasks())

    async def test_overlapping_reconnect_survives_old_stream_cleanup(self):
        old = await self.stream()
        new = await self.stream()
        self.bus.emit_log(self.task, 'test')
        for stream in (old, new):
            self.assertEqual((await self.read(stream))['message'], 'test')
        await old.aclose()
        self.bus.emit_complete(self.task, False, {'cancelled': True})
        self.assertTrue((await self.read(new))['result']['cancelled'])

    async def test_expired_stream_does_not_create_an_empty_heartbeat_loop(self):
        loop = asyncio.get_running_loop()
        with patch.object(loop, 'call_later') as schedule:
            self.bus.emit_complete(self.task, True)
            await asyncio.sleep(0)
        delay, expire, *args = schedule.call_args.args
        self.assertGreater(delay, 0)
        expire(*args)
        with self.assertRaises(HTTPException) as error:
            await self.stream()
        self.assertEqual(error.exception.status_code, 404)
