from __future__ import annotations

import json
import logging
import os
import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import httplib2
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload
from newsroom_core.models import YouTubeResult

log = logging.getLogger("newsroom_youtube")

UPLOAD_SCOPE = "https://www.googleapis.com/auth/youtube.upload"
TOKEN_URI = "https://oauth2.googleapis.com/token"
PRIVACIES = ("private", "unlisted", "public")
DEFAULT_CATEGORY = "25"
CHUNK_BYTES = 8 * 1024 * 1024
MAX_RETRIES = 8
RETRY_STATUSES = {500, 502, 503, 504}
MAX_TITLE = 100
MAX_DESCRIPTION_BYTES = 5000
MAX_TAG_CHARS = 450
CREDENTIAL_VARS = ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN")
RESULT_FILE = "youtube_result.json"


class UploadError(Exception):
    pass


@dataclass
class VideoSpec:
    path: Path
    title: str
    description: str
    tags: list[str]
    thumbnail: Path | None = None


@dataclass
class Plan:
    episode_dir: Path
    privacy: str
    forced_private: bool
    category_id: str
    synthetic: bool
    video: VideoSpec
    short: VideoSpec | None


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except json.JSONDecodeError as exc:
        raise UploadError(f"{path} is not valid JSON: {exc}") from exc


def _clean(text: str) -> str:
    return text.replace("<", "").replace(">", "")


def _title(text: str) -> str:
    return _clean(text).strip()[:MAX_TITLE]


def _description(text: str) -> str:
    text = _clean(text)
    return text.encode()[:MAX_DESCRIPTION_BYTES].decode(errors="ignore")


def _tags(tags: list[str]) -> list[str]:
    kept, used = [], 0
    for tag in tags:
        tag = _clean(tag).strip()
        if tag and used + len(tag) <= MAX_TAG_CHARS:
            kept.append(tag)
            used += len(tag)
    return kept


def short_title(title: str) -> str:
    if "#shorts" in title.lower():
        return _title(title)
    return _title(f"{title[: MAX_TITLE - len(' #Shorts')].rstrip()} #Shorts")


def needs_review(episode_dir: Path) -> bool:
    path = episode_dir / "guardrails.json"
    if not path.exists():
        log.warning("%s not found; treating the episode as needing review", path)
        return True
    return bool(_read_json(path).get("needs_review"))


def _synthetic(env) -> bool:
    raw = env.get("YOUTUBE_SYNTHETIC_MEDIA", "true").strip().lower() or "true"
    if raw in ("true", "1"):
        return True
    if raw in ("false", "0"):
        return False
    raise UploadError(f"YOUTUBE_SYNTHETIC_MEDIA must be true/false/1/0; got {raw!r}")


def build_plan(episode_dir: Path, env: dict[str, str] | None = None) -> Plan:
    env = os.environ if env is None else env
    if not episode_dir.is_dir():
        raise UploadError(f"episode directory not found: {episode_dir}")
    for name in ("video.mp4", "youtube.json"):
        if not (episode_dir / name).is_file():
            raise UploadError(f"{episode_dir / name} not found; run the voice and studio steps first")

    privacy = env.get("YOUTUBE_PRIVACY", "private").strip().lower() or "private"
    if privacy not in PRIVACIES:
        raise UploadError(f"YOUTUBE_PRIVACY must be one of {', '.join(PRIVACIES)}; got {privacy!r}")
    forced = False
    if needs_review(episode_dir) and privacy != "private":
        log.warning("episode needs human review (guardrails.json flagged or missing); forcing "
                    "privacy private (requested %s)", privacy)
        privacy, forced = "private", True

    meta = _read_json(episode_dir / "youtube.json")
    for key in ("title", "description", "tags"):
        if key not in meta:
            raise UploadError(f"{episode_dir / 'youtube.json'} is missing {key!r}")
    thumbnail = episode_dir / "thumbnail.png"
    if not thumbnail.is_file():
        log.warning("%s not found; uploading without a custom thumbnail", thumbnail)
    video = VideoSpec(episode_dir / "video.mp4", _title(meta["title"]),
                      _description(meta["description"]), _tags(meta["tags"]),
                      thumbnail if thumbnail.is_file() else None)

    short = None
    if (episode_dir / "short.mp4").is_file():
        short_meta = episode_dir / "short.json"
        if short_meta.is_file():
            data = _read_json(short_meta)
            short = VideoSpec(episode_dir / "short.mp4", short_title(data["title"]),
                              _description(data["description"]), _tags(meta["tags"]))
        else:
            log.warning("short.mp4 present but short.json missing; skipping the Short")
    return Plan(episode_dir, privacy, forced, env.get("YOUTUBE_CATEGORY_ID", DEFAULT_CATEGORY),
                _synthetic(env), video, short)


def credentials_from_env(env: dict[str, str] | None = None) -> Credentials:
    env = os.environ if env is None else env
    missing = [name for name in CREDENTIAL_VARS if not env.get(name)]
    if missing:
        raise UploadError(f"missing credentials: set {', '.join(missing)}")
    return Credentials(
        token=None, refresh_token=env["YOUTUBE_REFRESH_TOKEN"], token_uri=TOKEN_URI,
        client_id=env["YOUTUBE_CLIENT_ID"], client_secret=env["YOUTUBE_CLIENT_SECRET"],
        scopes=[UPLOAD_SCOPE])


def _retryable(exc: Exception) -> bool:
    if isinstance(exc, HttpError):
        return exc.resp.status in RETRY_STATUSES
    return isinstance(exc, (ConnectionError, TimeoutError, httplib2.HttpLib2Error))


def _resumable_insert(request, sleep: Callable[[float], None]) -> dict:
    response, attempt = None, 0
    while response is None:
        try:
            status, response = request.next_chunk()
            if status:
                log.info("uploaded %d%%", int(status.progress() * 100))
        except Exception as exc:
            if not _retryable(exc) or attempt >= MAX_RETRIES:
                raise
            attempt += 1
            delay = min(2**attempt, 60) + random.random()
            log.warning("upload interrupted (%s); retry %d/%d in %.0fs", exc, attempt,
                        MAX_RETRIES, delay)
            sleep(delay)
    return response


def _upload_video(youtube, spec: VideoSpec, privacy: str, category_id: str, synthetic: bool,
                  sleep: Callable[[float], None]) -> str:
    body = {
        "snippet": {"title": spec.title, "description": spec.description, "tags": spec.tags,
                    "categoryId": category_id},
        "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False,
                   "containsSyntheticMedia": synthetic},
    }
    media = MediaFileUpload(str(spec.path), mimetype="video/mp4", chunksize=CHUNK_BYTES,
                            resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    return _resumable_insert(request, sleep)["id"]


def _set_thumbnail(youtube, video_id: str, thumbnail: Path) -> bool:
    try:
        youtube.thumbnails().set(
            videoId=video_id,
            media_body=MediaFileUpload(str(thumbnail), mimetype="image/png")).execute()
        return True
    except HttpError as exc:
        log.warning("thumbnails.set failed for %s: %s", video_id, exc)
        return False


def _watch_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


def _write_result(episode_dir: Path, result: YouTubeResult) -> None:
    (episode_dir / RESULT_FILE).write_text(result.model_dump_json(indent=2))


def describe(plan: Plan) -> str:
    lines = [f"episode: {plan.episode_dir}", f"privacy: {plan.privacy}"
             + (" (forced: episode needs human review)" if plan.forced_private else ""),
             f"category: {plan.category_id}", "selfDeclaredMadeForKids: false",
             f"containsSyntheticMedia: {str(plan.synthetic).lower()}"]
    for label, spec in (("video", plan.video), ("short", plan.short)):
        if spec:
            lines += [f"{label}: {spec.path.name}", f"  title: {spec.title}",
                      f"  description: {len(spec.description)} chars, {len(spec.tags)} tags"]
            if spec.thumbnail:
                lines.append(f"  thumbnail: {spec.thumbnail.name}")
    if not plan.short:
        lines.append("short: none")
    return "\n".join(lines)


def run_upload(plan: Plan, youtube=None, sleep: Callable[[float], None] = time.sleep,
               env: dict[str, str] | None = None) -> YouTubeResult:
    result_path = plan.episode_dir / RESULT_FILE
    existing = YouTubeResult.model_validate(_read_json(result_path)) if result_path.exists() else None
    if existing and (existing.short_id or not plan.short):
        log.info("already uploaded: %s", existing.url)
        return existing
    if youtube is None:
        youtube = build("youtube", "v3", credentials=credentials_from_env(env),
                        cache_discovery=False)

    if existing:
        result = existing
        log.info("video already uploaded (%s); uploading the Short only", result.url)
    else:
        video_id = _upload_video(youtube, plan.video, plan.privacy, plan.category_id, plan.synthetic, sleep)
        thumb = bool(plan.video.thumbnail) and _set_thumbnail(youtube, video_id, plan.video.thumbnail)
        result = YouTubeResult(
            video_id=video_id, url=_watch_url(video_id), privacy=plan.privacy,
            thumbnail_set=thumb, uploaded_at=datetime.now(UTC).isoformat(timespec="seconds"))
        _write_result(plan.episode_dir, result)
        log.info("uploaded %s (%s)", result.url, plan.privacy)

    if plan.short:
        short_id = _upload_video(youtube, plan.short, plan.privacy, plan.category_id, plan.synthetic, sleep)
        result = result.model_copy(update={"short_id": short_id, "short_url": _watch_url(short_id)})
        _write_result(plan.episode_dir, result)
        log.info("uploaded Short %s", result.short_url)
    return result
