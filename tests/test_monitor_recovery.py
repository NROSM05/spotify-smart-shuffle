import asyncio
import os
import unittest
from unittest.mock import AsyncMock, Mock, patch

from requests.exceptions import ConnectionError, Timeout

from cryptography.fernet import Fernet

# Backend modules initialise their database and token cipher at import time.
with patch.dict(os.environ, {
    "DATABASE_URL": "sqlite:///:memory:",
    "TOKEN_ENCRYPTION_KEY": Fernet.generate_key().decode(),
}):
    from backend import playback_monitor as monitor
    from backend import playback_service as service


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


class QueuePollTests(unittest.TestCase):
    """Exercise the real monitor and queue service together without contacting Spotify."""
    uid = 32123

    def setUp(self):
        monitor.clear_playback(self.uid)
        self.addCleanup(monitor.clear_playback, self.uid)
        self.spotify = Mock()
        self.now = Mock()
        self.match = Mock(return_value={"chain_name": "private chain", "next_track_id": "B"})
        for p in (patch.object(monitor, "SessionLocal"),
                  patch.object(monitor, "get_current_track", self.now),
                  patch.object(service, "find_matching_chain", self.match),
                  patch.object(service, "get_spotify_client", return_value=self.spotify)):
            p.start()
            self.addCleanup(p.stop)
        self.empty = {"currently_playing": {"id": "A"}, "queue": []}

    def poll(self, song="A", playing=True):
        self.now.return_value = dict(id=song, name="private song", is_playing=playing,
                                     progress_ms=5000 * self.now.call_count)
        monitor.process_user_playback(self.uid)

    def test_exhausted_reads_recover_once_and_log_without_content(self):
        self.spotify.queue.side_effect = [Timeout("private error"), ConnectionError(), self.empty]
        with self.assertLogs(monitor.logger, level="INFO") as logs:
            self.poll()
            self.spotify.add_to_queue.assert_not_called()
            self.poll()
            self.poll()
        self.assertEqual(self.spotify.queue.call_count, 3)
        self.spotify.add_to_queue.assert_called_once_with("spotify:track:B")
        output = " ".join(logs.output)
        self.assertIn("status=queue_read_failed action=defer", output)
        self.assertIn("phase=recovery status=queued", output)
        self.assertNotIn("private", output)
        self.assertNotIn(str(self.uid), output)

    def test_unknown_current_on_retry_recovers(self):
        self.spotify.queue.side_effect = [Timeout(), {"queue": []}, self.empty]
        self.poll()
        self.spotify.add_to_queue.assert_not_called()
        self.poll()
        self.spotify.add_to_queue.assert_called_once()

    def test_first_read_without_current_waits_for_confirmation(self):
        self.spotify.queue.side_effect = [{"queue": []}, self.empty]
        self.poll()
        self.spotify.add_to_queue.assert_not_called()
        self.poll()
        self.spotify.add_to_queue.assert_called_once()

    def test_known_track_change_is_not_a_transient_read_failure(self):
        self.spotify.queue.side_effect = [Timeout(), dict(self.empty, currently_playing={"id": "X"})]
        self.poll()
        self.poll()
        self.assertEqual(self.spotify.queue.call_count, 2)
        self.assertNotIn(self.uid, monitor.pending_reads)
        self.spotify.add_to_queue.assert_not_called()

    def test_recovery_is_bounded_and_must_confirm_track_and_queue(self):
        for response in (Timeout(), {"queue": []}, {"currently_playing": {"id": "A"}},
                         {"currently_playing": {"id": "X"}, "queue": []},
                         dict(self.empty, queue=[{"id": "X"}, {"id": "B"}])):
            with self.subTest(response=response):
                monitor.clear_playback(self.uid)
                self.spotify.reset_mock()
                self.spotify.queue.side_effect = [Timeout(), Timeout(), response]
                for _ in range(5):
                    self.poll()
                self.assertEqual(self.spotify.queue.call_count, 3)
                self.spotify.add_to_queue.assert_not_called()

    def test_ambiguous_write_never_schedules_recovery(self):
        for reads in ([self.empty], [Timeout(), Timeout(), self.empty]):
            with self.subTest(reads=len(reads)):
                monitor.clear_playback(self.uid)
                self.spotify.reset_mock()
                self.spotify.queue.side_effect = reads
                self.spotify.add_to_queue.side_effect = Timeout("private error")
                with self.assertLogs(monitor.logger, level="WARNING") as logs:
                    for _ in range(4):
                        self.poll()
                self.assertIn("write_outcome_unknown action=stop", logs.output[-1])
                self.assertEqual(self.spotify.queue.call_count, len(reads))
                self.spotify.add_to_queue.assert_called_once()

    def test_recheck_chain_and_discard_pending_on_pause_or_change(self):
        for event in ("pause", "change", "disable"):
            with self.subTest(event=event):
                monitor.clear_playback(self.uid)
                self.match.return_value = {"chain_name": "pair", "next_track_id": "B"}
                self.spotify.queue.side_effect = [Timeout(), Timeout()]
                self.poll()
                self.assertIn(self.uid, monitor.pending_reads)
                self.match.return_value = None
                self.poll("X" if event == "change" else "A", playing=event != "pause")
                self.assertNotIn(self.uid, monitor.pending_reads)
                self.spotify.add_to_queue.assert_not_called()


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
