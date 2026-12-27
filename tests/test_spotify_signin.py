import os
import unittest
from unittest.mock import Mock, patch

from fastapi import HTTPException, Request
from requests.exceptions import Timeout
from spotipy.exceptions import SpotifyException

from cryptography.fernet import Fernet

with patch.dict(os.environ, {
    "DATABASE_URL": "sqlite:///:memory:",
    "TOKEN_ENCRYPTION_KEY": Fernet.generate_key().decode(),
    "SESSION_SECRET_KEY": "test-only",
    "ENABLE_PLAYBACK_MONITOR": "0",
}):
    from backend import main


class SignInTests(unittest.TestCase):
    def setUp(self):
        self.db = Mock()
        self.session = dict(spotify_oauth_state="valid", spotify_code_verifier="v",
                            spotify_code_challenge="c")
        auth = patch.object(main, "create_spotify_auth")
        self.addCleanup(auth.stop)
        self.client = auth.start().return_value
        self.client.get_access_token.return_value = "test-token"
        self.client.cache_handler.token_info = {"refresh_token": "placeholder"}
        profile = patch.object(main, "get_spotify_user")
        self.addCleanup(profile.stop)
        self.profile = profile.start()

    def callback(self, fragment, query=b"", state="valid", code="code"):
        request = Request({"type": "http", "session": self.session,
                           "headers": [(b"accept", b"text/html")], "query_string": query})
        result = main.spotify_callback(request, code=code, state=state, db=self.db)
        self.assertEqual(result.status_code, 303)
        home = "/" if main.PRODUCTION else "http://127.0.0.1:5173/"
        self.assertEqual(result.headers["location"], home + fragment)
        self.assertEqual(result.headers["cache-control"], "no-store")
        self.assertEqual(result.headers["referrer-policy"], "no-referrer")
        self.assertEqual(self.session, {})
        self.db.commit.assert_not_called()

    def test_cancel(self):
        self.callback("#login-cancelled", b"error=access_denied", code=None)
        self.client.get_access_token.assert_not_called()

    def test_untrusted_error_never_echoed(self):
        self.callback("#login-failed", b"error=unknown&error_description=private")
        self.client.get_access_token.assert_not_called()

    def test_state_checked_before_error(self):
        self.callback("#login-expired", b"error=access_denied", state="wrong")
        self.client.get_access_token.assert_not_called()

    def test_missing_verifier(self):
        del self.session["spotify_code_verifier"]
        self.callback("#login-expired")
        self.client.get_access_token.assert_not_called()

    def test_profile_denied(self):
        self.profile.side_effect = SpotifyException(403, -1, "private")
        self.callback("#login-restricted")

    def test_timeout(self):
        self.client.get_access_token.side_effect = Timeout()
        self.callback("#login-failed")
        self.profile.assert_not_called()

    def test_api_state_error(self):
        request = Request({"type": "http", "session": self.session, "headers": []})
        with self.assertRaises(HTTPException) as result:
            main.spotify_callback(request, state="wrong", db=self.db)
        self.assertEqual(result.exception.status_code, 400)
