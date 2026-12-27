"""Run with python -m unittest discover -s tests -v from the repository root."""
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from cryptography.fernet import Fernet
from fastapi import HTTPException, Request
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

with patch.dict(os.environ, DATABASE_URL="sqlite://", SESSION_SECRET_KEY="test-only",
                TOKEN_ENCRYPTION_KEY=Fernet.generate_key().decode(), SPOTIFY_CLIENT_ID="fake"):
    from backend import main as api, playback_service as player
    from backend.models import Base, User
    from backend.security import decrypt_token

A, B, C = [letter * 22 for letter in "ABC"]


class ShuffleTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.db = Session(engine)
        self.addCleanup(self.db.close)
        self.user = User(spotify_id="listener")
        self.db.add(self.user)
        self.db.commit()
        self.uid = self.user.id
        self.args = dict(user_id=self.uid, current_user_id=self.uid, db=self.db)
        client = patch.object(player, "get_spotify_client")
        self.spotify = client.start().return_value
        self.addCleanup(client.stop)
        self.spotify.queue.return_value = {"queue": []}

    def create(self):
        data = api.ChainCreate(name="Night", tracks=[A, B, C])
        return api.create_chain(chain_data=data, **self.args)["id"]

    def play(self, song=A, playing=True):
        track = dict(id=song, name="Intro", is_playing=playing)
        return player.process_current_track(self.user, self.db, track)["status"]

    def toggle(self, key, enabled):
        api.set_chain_enabled(chain_id=key, state=api.ChainState(enabled=enabled), **self.args)

    def test_guest_denied(self):
        with self.assertRaises(HTTPException) as error:
            api.get_current_user_id(SimpleNamespace(session={}))
        self.assertEqual(error.exception.status_code, 401)

    @patch.object(api, "create_spotify_auth")
    def test_wrong_oauth_state(self, auth):
        req = Request({"type": "http", "headers": [], "query_string": b"",
                       "session": {"spotify_oauth_state": "expected"}})
        with self.assertRaises(HTTPException) as error:
            api.spotify_callback(req, "code", "other", self.db)
        self.assertEqual(error.exception.status_code, 400)
        auth.assert_not_called()

    @patch.object(api, "get_spotify_user", return_value={"id": "listener"})
    @patch.object(api, "create_spotify_auth")
    def test_login(self, auth, profile):
        req = Request({
            "type": "http", "headers": [(b"accept", b"text/html")], "query_string": b"",
            "session": dict(spotify_oauth_state="ok", spotify_code_verifier="proof",
                            spotify_code_challenge="challenge"),
        })
        auth.return_value.get_access_token.return_value = "access"
        auth.return_value.cache_handler.token_info = dict(
            access_token="access", refresh_token="refresh", expires_at=2000000000)
        response = api.spotify_callback(req, "code", "ok", self.db)
        self.assertEqual(response.status_code, 303)
        self.assertEqual(req.session, {"user_id": self.uid})
        self.assertEqual(decrypt_token(self.user.refresh_token_encrypted), "refresh")

    def test_edit_and_delete(self):
        key = self.create()
        data = api.ChainCreate(name="Dawn", tracks=[C, A])
        api.update_chain(chain_id=key, chain_data=data, **self.args)
        self.assertEqual(api.get_user_chains(**self.args),
                         [dict(id=key, name="Dawn", tracks=[C, A], enabled=True)])
        api.delete_chain(chain_id=key, **self.args)
        self.assertEqual(api.get_user_chains(**self.args), [])

    def test_other_users_chain_hidden(self):
        key = self.create()
        with self.assertRaises(HTTPException) as error:
            api.set_chain_enabled(self.uid+1, key, api.ChainState(enabled=False),
                                  self.db, self.uid+1)
        self.assertEqual(error.exception.status_code, 404)
        self.assertTrue(api.get_user_chains(**self.args)[0]["enabled"])

    def test_next_song(self):
        self.create()
        self.assertEqual(self.play(B), "queued")
        self.spotify.add_to_queue.assert_called_once_with("spotify:track:" + C)

    def test_duplicate_anywhere_in_queue(self):
        self.create()
        self.spotify.queue.return_value = {"queue": [{"id": C}, None, {"id": B}]}
        self.assertEqual(self.play(), "already_queued")
        self.spotify.add_to_queue.assert_not_called()

    def test_disabled_then_reenabled(self):
        key = self.create()
        self.toggle(key, False)
        self.db.expire_all()
        self.assertEqual(self.play(), "no_match")
        self.spotify.queue.assert_not_called()
        self.toggle(key, True)
        self.assertEqual(self.play(), "queued")

    def test_paused_and_final_track(self):
        self.create()
        self.assertEqual(self.play(playing=False), "not_playing")
        self.assertEqual(self.play(C), "no_match")
        self.spotify.add_to_queue.assert_not_called()
