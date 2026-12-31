import asyncio
import logging

from backend.database import SessionLocal
from backend.models import User
from backend.playback_service import get_current_track, process_current_track

from sqlalchemy import select


last_seen_progress = {}
last_seen_track_ids = {}
pending_reads = {}
logger = logging.getLogger("uvicorn.error")


def clear_playback(user_id):
    last_seen_progress.pop(user_id, None)
    last_seen_track_ids.pop(user_id, None)
    pending_reads.pop(user_id, None)


async def monitor_user_playback(user_id: int):
    while True:
        try:
            await asyncio.to_thread(process_user_playback, user_id)
        except Exception as exc:
            logger.warning("playback event=poll_error error=%s", type(exc).__name__)

        await asyncio.sleep(5)


def process_user_playback(user_id: int):
    with SessionLocal() as db:
        user = db.get(User, user_id)

        if user is None:
            clear_playback(user_id)
            return

        track = get_current_track(user, db)
        # Consume this before processing. Exceptions must never re-arm a write.
        pending_track = pending_reads.pop(user_id, None)

        if not track or not track["is_playing"]:
            clear_playback(user_id)
            return

        previous_progress = last_seen_progress.get(user_id)
        current_progress = track.get("progress_ms")
        current_track_id = track["id"]
        track_changed = last_seen_track_ids.get(user_id) != current_track_id
        playback_restarted = (
            not track_changed
            and previous_progress is not None
            and current_progress is not None
            and current_progress < previous_progress - 3000
        )
        last_seen_track_ids[user_id] = current_track_id
        if track_changed or current_progress is not None:
            last_seen_progress[user_id] = current_progress

        recovery = pending_track == current_track_id and not track_changed and not playback_restarted
        if not (track_changed or playback_restarted or recovery):
            return
        phase = "recovery" if recovery else "initial"
        result = process_current_track(user, db, track=track, monitor_pass=phase)
        status = result["status"]
        if status in ("queue_read_failed", "playback_unconfirmed", "queue_unconfirmed"):
            if not recovery:
                pending_reads[user_id] = current_track_id
            logger.warning("playback phase=%s status=%s action=%s", phase, status,
                           "stop" if recovery else "defer")
        elif status == "write_outcome_unknown":
            logger.warning("playback phase=%s status=%s action=stop", phase, status)
        elif status != "no_match" or recovery:
            logger.info("playback phase=%s status=%s", phase, status)


def get_monitorable_user_ids():
    with SessionLocal() as db:
        statement = select(User.id).where(
            User.access_token_encrypted.is_not(None),
            User.refresh_token_encrypted.is_not(None),
        )
        return list(db.scalars(statement).all())

async def manage_playback_monitors():
    monitor_tasks = {}

    try:
        while True:
            try:
                user_ids = await asyncio.to_thread(get_monitorable_user_ids)
            except Exception as exc:
                # An unavailable database does not mean every user signed out.
                print(f"Monitor refresh failed ({type(exc).__name__}), retrying in 10s")
                await asyncio.sleep(10)
                continue
            active_user_ids = set(user_ids)

            for user_id in list(monitor_tasks):
                if user_id not in active_user_ids:
                    task = monitor_tasks.pop(user_id)
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
                    clear_playback(user_id)
                    print(f"Stopped playback monitor for user {user_id}")

            for user_id in user_ids:
                if user_id not in monitor_tasks:
                    monitor_tasks[user_id] = asyncio.create_task(
                        monitor_user_playback(user_id)
                    )
                    print(f"Started playback monitor for user {user_id}")

            await asyncio.sleep(10)

    finally:
        for task in monitor_tasks.values():
            task.cancel()

        await asyncio.gather(
            *monitor_tasks.values(),
            return_exceptions=True,
        )
