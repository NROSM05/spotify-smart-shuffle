# Smart Shuffle

Keep favourite song transitions together while shuffling a playlist. Build an ordered chain like **Metro Spider → I Can't Save You**, then let Smart Shuffle watch for the first track and add the second to your Spotify queue.

**[Try the interactive demo](https://http--smart-shuffle-api--tzhznbbdy86m.code.run/?demo=1)** · [Open the app](https://http--smart-shuffle-api--tzhznbbdy86m.code.run/) · [CI runs](https://github.com/NROSM05/spotify-smart-shuffle/actions/workflows/smart-shuffle.yml)

## Try it in 30 seconds

The demo runs entirely in your browser with fictional tracks. No Spotify account is required. It simulates queue changes without playing audio.

1. With **Last Light** selected, switch **Night drive** off. Watch **Afterglow** disappear from the queue preview.
2. Switch the chain back on and click **Next song**. The simulator advances to **Afterglow** and suggests **Midnight Drive**.
3. Build your own chain or edit a sample. Refresh to restore the original tracks and chains.

![Smart Shuffle demo showing Last Light, its suggested follow-up Afterglow, and three switchable chains](docs/demo.png)

## Live playback

Sign in with an authorised Spotify account, search for songs or paste Spotify track links, and save tracks in playback order. You can reorder tracks, edit chains, or disable a transition without deleting it.

With monitoring enabled, the server keeps checking playback after you close the dashboard. For a chain A → B → C, it queues B when A plays, then checks again when B starts. Paused playback and the last track in a chain trigger no addition.

**Queue behaviour.** The app checks the queue returned by Spotify before adding a track. If B already appears anywhere in that queue, it skips the addition. Existing queued songs can still play first. The app does not rearrange them or control crossfade timing.

## Architecture

```mermaid
flowchart LR
    UI[React dashboard] -->|HTTPS| API[FastAPI]
    API -->|Sessions and chains| DB[(PostgreSQL)]
    API -->|PKCE login and track search| SP[Spotify Web API]
    API -->|Starts when enabled| M[Playback monitor]
    M -->|Read enabled chains| DB
    M -->|Check playback and queue tracks| SP
```

- **React and Vite** provide the dashboard and a separate browser-only simulator.
- **FastAPI and Spotipy** handle Spotify OAuth with PKCE. The backend stores sessions in PostgreSQL and encrypts Spotify tokens with Fernet.
- **SQLAlchemy and Alembic** manage user data, chains and schema revisions. Chain operations check ownership against the signed-in user.
- **Northflank** runs the web container. Neon hosts PostgreSQL. The production image serves the compiled frontend and API from the same origin.

## Run the demo locally

Use Node.js 22 and npm. From the repository root, run

```sh
npm --prefix frontend ci
npm --prefix frontend run dev
```

Open [the local demo](http://127.0.0.1:5173/?demo=1). You can stop here to explore the simulator.

## Run with Spotify

Keep Vite running. In a second terminal, use Python 3.12 and a dedicated local PostgreSQL database. The following commands use PowerShell.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Register `http://127.0.0.1:8001/auth/callback` in your [Spotify developer dashboard](https://developer.spotify.com/dashboard). Use an account authorised for your Spotify app with access to queue controls.

Generate two independent keys locally.

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Create a root `.env` file with the first output as the session secret and the second as the encryption key. Replace the placeholders and keep this file private.

```dotenv
APP_ENV=development
SPOTIFY_CLIENT_ID=your_client_id
SESSION_SECRET_KEY=first_output
TOKEN_ENCRYPTION_KEY=second_output
DATABASE_URL=postgresql+psycopg2://user:password@127.0.0.1:5432/smart_shuffle
ENABLE_PLAYBACK_MONITOR=0
```

### Initialise the database

**New, empty database only.** The first migration assumes an existing schema. Create the current tables from the models and mark the database at the current revision.

```powershell
python -c "from backend.database import engine; from backend.models import Base; Base.metadata.create_all(engine)"
python -m alembic stamp head
```

**Existing database with an Alembic revision.** Back up the database before upgrading. Run the following commands instead of the first-time setup.

```powershell
python -m alembic current
python -m alembic upgrade head
```

### Start the API

```powershell
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8001
```

Open [the dashboard](http://127.0.0.1:5173/) and sign in. Vite forwards API requests to port 8001. To test automatic queueing, first stop any other monitor for the same Spotify account, set `ENABLE_PLAYBACK_MONITOR=1` and restart the API.

## Tests and deployment

```sh
python -m unittest discover -s tests -v
npm --prefix frontend run build
docker build -f Dockerfile.web -t smart-shuffle .
```

GitHub Actions runs the backend tests and frontend build. The tests cover login and OAuth state, access restrictions, chain updates, disabled chains, paused playback and duplicate prevention.

For a hosted deployment, use the repository root as the build context and `Dockerfile.web` as the Dockerfile. Expose HTTP port 8000 behind HTTPS.

1. Configure the runtime variables above with production credentials, a persistent encryption key and the hosted PostgreSQL connection string. Preserve the database provider's TLS parameters.
2. Set `APP_ENV=production` and `PUBLIC_URL` to the public HTTPS origin without a trailing slash. Register that origin followed by `/auth/callback` in Spotify.
3. Prepare the database from a checkout containing the Alembic files. Start with monitoring disabled and verify login and chain access.
4. Run one worker and one replica when monitoring is enabled. Stop any previous monitor before switching on the new one.

`GET /health` reports service status and the monitor setting. Verify database access by loading saved chains and test queueing separately with an active Spotify device.

### Diagnosing missed transitions

The monitor retries a timed-out or disconnected queue read once immediately.
If both reads fail, the current track cannot be confirmed, or the queue list is
missing, it defers one check to the next poll. That poll checks playback,
the enabled chain and the queue again. It makes at most one queue read for
recovery. A pause or track change discards the pending check. A new playback
or a restart is handled separately. Pending checks are local to one worker.

Filter service logs for `playback phase=`. An initial `action=defer` means no
write was attempted. Count `phase=recovery status=queued` for successful
recovery writes and `already_queued` for avoided duplicates.
`playback_changed` means the tracks differed. A recovery with `action=stop`
ends the attempt. A `write_outcome_unknown` may already have reached Spotify.
Never automatically repeat that write. Queue acceptance cannot establish
the order actually heard. These events omit song names and account IDs.

Independent project by [Nour Osman](https://github.com/NROSM05). Spotify has no affiliation with this project.
