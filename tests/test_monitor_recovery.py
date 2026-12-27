import asyncio
import os
import unittest
from unittest.mock import AsyncMock, patch

from cryptography.fernet import Fernet

# Backend modules initialise their database and token cipher at import time.
with patch.dict(os.environ, {
    "DATABASE_URL": "sqlite:///:memory:",
    "TOKEN_ENCRYPTION_KEY": Fernet.generate_key().decode(),
}):
    from backend import playback_monitor as monitor


class PlaybackPollTests(unittest.TestCase):
    def setUp(self):
        for state in (monitor.last_seen_progress, monitor.last_seen_track_ids):
            self.addCleanup(state.pop, 98765, None)
        self._start(patch.object(monitor, "SessionLocal"))
        self.read = self._start(patch.object(monitor, "get_current_track"))
        self.process = self._start(patch.object(
            monitor, "process_current_track", return_value={"status": "no_match"}
        ))

    def _start(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def poll(self, progress, song="A", playing=True):
        self.read.return_value = {"id": song, "is_playing": playing, "progress_ms": progress}
        monitor.process_user_playback(98765)

    def test_unknown_progress_does_not_break_restart_detection(self):
        self.poll(15000)
        self.poll(None)
        self.poll(500)
        self.assertEqual(self.process.call_count, 2)

    def test_unknown_progress_on_new_song_does_not_inherit_old_position(self):
        self.poll(50000)
        self.poll(None, "B")
        self.poll(1000, "B")
        self.assertEqual(self.process.call_count, 2)

    def test_pause_then_resume_checks_once(self):
        self.poll(1000)
        self.poll(5000, playing=False)
        self.assertEqual(self.process.call_count, 1)
        self.poll(5000)
        self.poll(9000)
        self.assertEqual(self.process.call_count, 2)


class ManagerTests(unittest.IsolatedAsyncioTestCase):
    async def test_failed_refresh_keeps_current_users_and_recovers(self):
        async def refresh(func, *args):
            return func(*args)

        workers = AsyncMock()
        async def tick(seconds):
            await yield_once(0)
            if lookup.call_count == 3:
                raise asyncio.CancelledError()

        yield_once = asyncio.sleep
        with patch.object(monitor, "get_monitorable_user_ids",
                          side_effect=[[1], RuntimeError("offline"), [1, 2]]) as lookup, \
             patch.object(monitor.asyncio, "to_thread", refresh), \
             patch.object(monitor.asyncio, "sleep", tick), \
             patch.object(monitor, "monitor_user_playback", workers):
            with self.assertRaises(asyncio.CancelledError):
                await monitor.manage_playback_monitors()
        self.assertEqual([call.args[0] for call in workers.await_args_list], [1, 2])
