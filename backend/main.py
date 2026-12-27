from datetime import datetime, timezone
from backend.security import encrypt_token
import json
import os
import secrets

from backend.playback_service import process_current_track
from backend.playback_service import find_matching_chain
from backend.playback_service import get_current_track, queue_track, get_spotify_client
from spotipy.exceptions import SpotifyException, SpotifyOauthError
from requests.exceptions import RequestException
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette_session import SessionMiddleware
from backend.database import get_db
from backend.models import Chain, User
from backend.spotify_service import create_spotify_auth, get_spotify_user
from backend.session_backend import PostgresSessionBackend

import asyncio
from contextlib import asynccontextmanager
from backend.playback_monitor import manage_playback_monitors

load_dotenv()

PRODUCTION = os.getenv("APP_ENV") == "production"
ORIGIN = os.getenv("PUBLIC_URL", "").rstrip("/") if PRODUCTION else ""
if ORIGIN and not ORIGIN.startswith("https://"):
    raise RuntimeError("PUBLIC_URL must use HTTPS")
MONITOR = os.getenv("ENABLE_PLAYBACK_MONITOR", "0" if PRODUCTION else "1") == "1"
if PRODUCTION and MONITOR and not ORIGIN:
    raise RuntimeError("Configure PUBLIC_URL before enabling playback")


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not MONITOR:
        yield
        return
    manager_task = asyncio.create_task(manage_playback_monitors())

    try:
        yield
    finally:
        manager_task.cancel()
        try:
            await manager_task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="Smart Shuffle API",
    description="Backend API for Smart Shuffle 2.0",
    version="2.0.0",
    lifespan=lifespan,
)


app.add_middleware(
    SessionMiddleware,
    secret_key=os.environ["SESSION_SECRET_KEY"],
    cookie_name="smart_shuffle_session",
    max_age=14 * 24 * 60 * 60,
    same_site="lax",
    https_only=PRODUCTION,
    backend_type="redis",  # Selects server-side session mode
    custom_session_backend=PostgresSessionBackend(),
)

REDIRECT_URI = (ORIGIN if PRODUCTION else "http://127.0.0.1:8001") + "/auth/callback"
if PRODUCTION:
    app.mount("/assets", StaticFiles(directory="frontend/dist/assets"), name="assets")


@app.get("/health")
def health():
    return {"status": "ok", "monitor_enabled": MONITOR}



def get_current_user_id(request: Request) -> int:
    user_id = request.session.get("user_id")

    if user_id is None:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated. Please log in with Spotify.",
        )

    return int(user_id)


class ChainCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    tracks: list[str] = Field(min_length=2)


@app.get("/")
def home():
    if PRODUCTION:
        return FileResponse("frontend/dist/index.html", headers={"Cache-Control": "no-cache"})
    return {
        "message": "Smart Shuffle API is running!",
        "version": "2.0.0",
    }


@app.get("/auth/login")
def spotify_login(request: Request):
    if PRODUCTION and not ORIGIN:
        raise HTTPException(503, "Spotify login is not configured yet.")
    auth = create_spotify_auth(REDIRECT_URI)
    state = secrets.token_urlsafe(32)

    authorization_url = auth.get_authorize_url(state=state)

    request.session["spotify_oauth_state"] = state
    request.session["spotify_code_verifier"] = auth.code_verifier
    request.session["spotify_code_challenge"] = auth.code_challenge

    return RedirectResponse(url=authorization_url)


def login_result(fragment=""):
    home_url = "/" if PRODUCTION else "http://127.0.0.1:5173/"
    return RedirectResponse(
        home_url + fragment,
        status_code=303,
        headers={"Referrer-Policy": "no-referrer", "Cache-Control": "no-store"},
    )


@app.get("/auth/callback")
def spotify_callback(
    request: Request,
    code: str = None,
    state: str = None,
    db: Session = Depends(get_db),
):
    expected_state = request.session.pop("spotify_oauth_state", None)
    code_verifier = request.session.pop("spotify_code_verifier", None)
    code_challenge = request.session.pop("spotify_code_challenge", None)
    browser = "text/html" in request.headers.get("accept", "")

    if not expected_state or not state or not state.isascii() or not secrets.compare_digest(
        expected_state, state
    ):
        if browser:
            return login_result("#login-expired")
        raise HTTPException(
            status_code=400,
            detail="Invalid OAuth state",
        )

    error = request.query_params.get("error")
    if error is not None:
        return login_result("#login-cancelled" if error == "access_denied" else "#login-failed")
    if not code or not code_verifier or not code_challenge:
        if browser:
            return login_result("#login-expired")
        detail = "Missing PKCE handshake parameters" if code else "Missing Spotify authorization code"
        raise HTTPException(status_code=400, detail=detail)

    if PRODUCTION and not ORIGIN:
        raise HTTPException(503, "Spotify login is not configured yet.")
    auth = create_spotify_auth(REDIRECT_URI)
    auth.code_verifier = code_verifier
    auth.code_challenge = code_challenge

    try:
        access_token = auth.get_access_token(code, check_cache=False)
        token_info = getattr(auth.cache_handler, "token_info", None)
        if not token_info or not token_info.get("refresh_token"):
            if browser:
                return login_result("#login-failed")
            raise HTTPException(500, "Spotify token information is incomplete.")
        spotify_user = get_spotify_user(access_token)
    except SpotifyException as exc:
        return login_result("#login-restricted" if exc.http_status == 403 else "#login-failed")
    except (SpotifyOauthError, RequestException):
        return login_result("#login-failed")

    user = db.scalar(
        select(User).where(User.spotify_id == spotify_user["id"])
    )

    if user is None:
        user = User(
            spotify_id=spotify_user["id"],
            display_name=spotify_user.get("display_name"),
        )
        db.add(user)
    else:
        user.display_name = spotify_user.get("display_name")

    user.access_token_encrypted = encrypt_token(token_info["access_token"])
    user.refresh_token_encrypted = encrypt_token(token_info["refresh_token"])
    user.token_expires_at = datetime.fromtimestamp(
        token_info["expires_at"],
        tz=timezone.utc,
    )
    db.commit()
    db.refresh(user)

    request.session.clear()
    request.session["user_id"] = user.id

    return login_result()


@app.get("/auth/me")
def session_profile(
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    user = db.get(User, current_user_id)
    if not user or not user.refresh_token_encrypted:
        raise HTTPException(status_code=401, detail="Reconnect Spotify.")
    return {"id": user.id, "display_name": user.display_name or "Spotify listener"}


@app.post("/auth/logout")
def spotify_logout(request: Request):
    if not request.session.get("user_id"):
        raise HTTPException(
            status_code=401,
            detail="Not authenticated.",
        )

    request.session.clear()

    return {
        "message": "Logged out successfully!",
        "connected": False,
    }

@app.post("/auth/disconnect")
def spotify_disconnect(
    request: Request,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    user = db.get(User, current_user_id)

    if user is None:
        raise HTTPException(
            status_code=404,
            detail="User not found",
        )

    user.access_token_encrypted = None
    user.refresh_token_encrypted = None
    user.token_expires_at = None

    db.commit()
    request.session.clear()

    return {
        "message": "Spotify disconnected successfully!",
        "connected": False,
    }

@app.get("/users/{user_id}/chains")
def get_user_chains(
    user_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    if user_id != current_user_id:
        raise HTTPException(
            status_code=403,
            detail="You cannot access another user's chains.",
        )

    chains = db.scalars(
        select(Chain).where(Chain.user_id == user_id)
    ).all()

    return [
        {
            "id": chain.id,
            "name": chain.name,
            "enabled": chain.enabled,
            "tracks": json.loads(chain.tracks_json),
        }
        for chain in chains
    ]


@app.post("/users/{user_id}/chains", status_code=201)
def create_chain(
    user_id: int,
    chain_data: ChainCreate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    if user_id != current_user_id:
        raise HTTPException(
            status_code=403,
            detail="You cannot access another user's chains.",
        )

    user = db.get(User, user_id)

    if user is None:
        raise HTTPException(
            status_code=404,
            detail="User not found",
        )

    chain = Chain(
        user_id=user_id,
        name=chain_data.name,
        tracks_json=json.dumps(chain_data.tracks),
    )

    db.add(chain)
    db.commit()
    db.refresh(chain)

    return {
        "id": chain.id,
        "name": chain.name,
        "enabled": chain.enabled,
        "tracks": chain_data.tracks,
    }


@app.put("/users/{user_id}/chains/{chain_id}")
def update_chain(
    user_id: int,
    chain_id: int,
    chain_data: ChainCreate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    if user_id != current_user_id:
        raise HTTPException(
            status_code=403,
            detail="You cannot access another user's chains.",
        )

    chain = db.scalar(
        select(Chain).where(
            Chain.id == chain_id,
            Chain.user_id == user_id,
        )
    )

    if chain is None:
        raise HTTPException(
            status_code=404,
            detail="Chain not found",
        )

    tracks = chain_data.tracks
    if not chain_data.name.strip() or len(set(tracks)) != len(tracks) or any(
        len(t) != 22 or not t.isascii() or not t.isalnum() for t in tracks
    ):
        raise HTTPException(status_code=422, detail="Invalid name or track list.")
    chain.name = chain_data.name.strip()
    chain.tracks_json = json.dumps(tracks)
    db.commit()
    return {"id": chain_id, "name": chain_data.name.strip(), "tracks": tracks, "enabled": chain.enabled}


class ChainState(BaseModel):
    enabled: bool = Field(strict=True)


@app.patch("/users/{user_id}/chains/{chain_id}/enabled")
def set_chain_enabled(
    user_id: int,
    chain_id: int,
    state: ChainState,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    if user_id != current_user_id:
        raise HTTPException(status_code=403, detail="Access denied.")
    chain = db.scalar(select(Chain).where(
        Chain.id == chain_id, Chain.user_id == current_user_id
    ))
    if chain is None:
        raise HTTPException(status_code=404, detail="Chain not found.")
    chain.enabled = state.enabled
    db.commit()
    return {"id": chain_id, "enabled": state.enabled}


@app.delete("/users/{user_id}/chains/{chain_id}")
def delete_chain(
    user_id: int,
    chain_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    if user_id != current_user_id:
        raise HTTPException(
            status_code=403,
            detail="You cannot access another user's chains.",
        )

    chain = db.scalar(
        select(Chain).where(
            Chain.id == chain_id,
            Chain.user_id == user_id,
        )
    )

    if chain is None:
        raise HTTPException(
            status_code=404,
            detail="Chain not found",
        )

    db.delete(chain)
    db.commit()

    return {"message": "Chain deleted successfully!"}

@app.get("/tracks/{track_id}")
def track_details(
    track_id: str,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    if len(track_id) != 22 or not track_id.isascii() or not track_id.isalnum():
        raise HTTPException(status_code=400, detail="Invalid track ID.")
    user = db.get(User, current_user_id)
    if not user:
        raise HTTPException(status_code=401, detail="Reconnect Spotify.")
    try:
        item = get_spotify_client(user, db).track(track_id)
    except SpotifyException as exc:
        status = exc.http_status if exc.http_status in (403, 404, 429) else 502
        raise HTTPException(status_code=status, detail="Track unavailable.") from None
    except RequestException:
        raise HTTPException(status_code=502, detail="Spotify unavailable.") from None
    images = (item.get("album") or {}).get("images") or []
    return {
        "name": item.get("name"),
        "artist": ", ".join(a["name"] for a in item.get("artists", [])),
        "artwork": images[-1].get("url") if images else None,
    }


@app.get("/search/tracks")
def search_tracks(
    q: str,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    query = q.strip()
    if not 1 <= len(query) <= 150:
        raise HTTPException(status_code=400, detail="Enter 1 to 150 characters.")
    user = db.get(User, current_user_id)
    if not user:
        raise HTTPException(status_code=401, detail="Reconnect Spotify.")
    try:
        result = get_spotify_client(user, db).search(q=query, type="track", limit=5)
    except SpotifyException as exc:
        status = exc.http_status if exc.http_status in (403, 429) else 502
        raise HTTPException(status_code=status, detail="Spotify search unavailable.") from None
    except RequestException:
        raise HTTPException(status_code=502, detail="Spotify unavailable.") from None

    tracks = []
    for item in (result.get("tracks") or {}).get("items") or []:
        if not item or not item.get("id") or item.get("is_playable") is False:
            continue
        album = item.get("album") or {}
        images = album.get("images") or []
        tracks.append({
            "id": item["id"],
            "name": item["name"],
            "artist": ", ".join(a["name"] for a in item.get("artists", [])),
            "album": album.get("name"),
            "artwork": images[-1].get("url") if images else None,
        })
    return {"tracks": tracks}


@app.get("/playback/current")
def current_playback(
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    user = db.get(User, current_user_id)

    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    track = get_current_track(user, db)

    return {"track": track}

class QueueTrackRequest(BaseModel):
    track_id: str = Field(min_length=22, max_length=22)


@app.post("/playback/queue")
def add_track_to_queue(
    data: QueueTrackRequest,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    if PRODUCTION and not MONITOR:
        raise HTTPException(503, "Playback automation is paused.")
    user = db.get(User, current_user_id)

    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    return queue_track(user, db, data.track_id)

@app.get("/playback/match")
def match_current_track(
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    user = db.get(User, current_user_id)

    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    track = get_current_track(user, db)

    if track is None:
        return {"track": None, "match": None}

    match = find_matching_chain(current_user_id, track["id"], db)

    return {"track": track, "match": match}

@app.post("/playback/process")
def process_playback(
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    if PRODUCTION and not MONITOR:
        raise HTTPException(503, "Playback automation is paused.")
    user = db.get(User, current_user_id)

    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    return process_current_track(user, db)