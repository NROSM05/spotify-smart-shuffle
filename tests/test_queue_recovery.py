import os
import unittest
from unittest.mock import Mock, patch

from requests.exceptions import Timeout
from cryptography.fernet import Fernet

# Backend modules initialise their database and token cipher at import time.
with patch.dict(os.environ, {
    "DATABASE_URL": "sqlite:///:memory:",
    "TOKEN_ENCRYPTION_KEY": Fernet.generate_key().decode(),
}):
    from backend import playback_service as service


class QueueRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.spotify = Mock()
        client = patch.object(service, "get_spotify_client", return_value=self.spotify)
        match = patch.object(service, "find_matching_chain", return_value={
            "chain_name": "Pair", "next_track_id": "B",
        })
        client.start()
        match.start()
        self.addCleanup(client.stop)
        self.addCleanup(match.stop)

    def process(self):
        return service.process_current_track(Mock(), Mock(), track={
            "id": "A", "name": "First", "is_playing": True,
        })

    def test_recovers_read(self):
        self.spotify.queue.side_effect = [Timeout(), {"currently_playing": {"id": "A"}, "queue": []}]
        self.assertEqual(self.process()["status"], "queued")
        self.spotify.add_to_queue.assert_called_once_with("spotify:track:B")

    def test_respects_queue_after_timeout(self):
        self.spotify.queue.side_effect = [Timeout(), {"currently_playing": {"id": "A"}, "queue": [{"id": "B"}]}]
        self.assertEqual(self.process()["status"], "already_queued")
        self.spotify.add_to_queue.assert_not_called()

    def test_skip_after_track_change(self):
        self.spotify.queue.side_effect = [Timeout(), {"currently_playing": {"id": "C"}}]
        self.assertEqual(self.process()["status"], "playback_changed")
        self.spotify.add_to_queue.assert_not_called()

    def test_stops_after_two_reads(self):
        self.spotify.queue.side_effect = Timeout()
        with self.assertRaises(Timeout):
            self.process()
        self.assertEqual(self.spotify.queue.call_count, 2)
        self.spotify.add_to_queue.assert_not_called()

    def test_never_retries_write(self):
        self.spotify.queue.return_value = {"queue": []}
        self.spotify.add_to_queue.side_effect = Timeout()
        with self.assertRaises(Timeout):
            self.process()
        self.spotify.add_to_queue.assert_called_once()

    def test_skip_if_track_changed_before_first_read(self):
        self.spotify.queue.return_value = {"currently_playing": {"id": "C"}, "queue": []}
        self.assertEqual(self.process()["status"], "playback_changed")
        self.spotify.add_to_queue.assert_not_called()
