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
from newsroom_core.models import PlaylistEntry, YouTubeResult

log = logging.getLogger("newsroom_youtube")

UPLOAD_SCOPE = "https://www.googleapis.com/auth/youtube.upload"
FORCE_SSL_SCOPE = "https://www.googleapis.com/auth/youtube.force-ssl"
SCOPES = [UPLOAD_SCOPE, FORCE_SSL_SCOPE]
REAUTH_HINT = ("re-run `newsroom-youtube auth` and update /newsroom/youtube/refresh_token in "
               "SSM Parameter Store")
DEFAULT_PLAYLIST = "Bits & Bulls — Daily Market Wrap"
DEFAULT_SHORTS_PLAYLIST = "Bits & Bulls Shorts"
TOPIC_PREFIX = "Bits & Bulls"
PLAYLIST_DESCRIPTION = "Daily AI-produced market and tech news from Bits & Bulls, by Aeqora LLC (aeqora.ai)."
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
SITE_FILE = "youtube_embed.json"
PUBLIC_PRIVACIES = ("public", "unlisted")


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
    captions: Path | None = None
    main_playlists: tuple[str, ...] = ()
    short_playlist: str | None = None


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


def _flag(env, name: str) -> bool:
    raw = env.get(name, "true").strip().lower() or "true"
    if raw in ("true", "1"):
        return True
    if raw in ("false", "0"):
        return False
    raise UploadError(f"{name} must be true/false/1/0; got {raw!r}")


def _synthetic(env) -> bool:
    return _flag(env, "YOUTUBE_SYNTHETIC_MEDIA")


def topic_titles(episode_dir: Path) -> list[str]:
    path = episode_dir / "episode.json"
    if not path.is_file():
        return []
    scenes = _read_json(path).get("scenes", [])
    tracks: list[str] = []
    for scene in scenes:
        track = "Markets" if scene.get("type") == "market" else scene.get("category")
        if track and track not in tracks:
            tracks.append(track)
    return [f"{TOPIC_PREFIX} — {t if t == 'Markets' else f'{t} News'}" for t in tracks]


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
    captions = None
    if _flag(env, "YOUTUBE_CAPTIONS"):
        captions = episode_dir / "captions.srt"
        if not captions.is_file():
            log.warning("%s not found; skipping captions", captions)
            captions = None
    main_playlists: tuple[str, ...] = ()
    short_playlist = None
    if _flag(env, "YOUTUBE_PLAYLISTS"):
        main = env.get("YOUTUBE_PLAYLIST", "").strip() or DEFAULT_PLAYLIST
        main_playlists = tuple(dict.fromkeys([main, *topic_titles(episode_dir)]))
        short_playlist = (env.get("YOUTUBE_SHORTS_PLAYLIST", "").strip()
                          or DEFAULT_SHORTS_PLAYLIST) if short else None
    return Plan(episode_dir, privacy, forced, env.get("YOUTUBE_CATEGORY_ID", DEFAULT_CATEGORY),
                _synthetic(env), video, short, captions, main_playlists, short_playlist)


def credentials_from_env(env: dict[str, str] | None = None) -> Credentials:
    env = os.environ if env is None else env
    missing = [name for name in CREDENTIAL_VARS if not env.get(name)]
    if missing:
        raise UploadError(f"missing credentials: set {', '.join(missing)}")
    return Credentials(
        token=None, refresh_token=env["YOUTUBE_REFRESH_TOKEN"], token_uri=TOKEN_URI,
        client_id=env["YOUTUBE_CLIENT_ID"], client_secret=env["YOUTUBE_CLIENT_SECRET"],
        scopes=SCOPES)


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


def _scope_error(exc: HttpError) -> bool:
    text = f"{exc} {exc.content!r}".lower()
    return exc.resp.status == 403 and ("insufficientpermissions" in text or "insufficient" in text
                                       and "scope" in text)


def _warn_failure(what: str, exc: HttpError) -> bool:
    if _scope_error(exc):
        log.warning("%s failed: missing the youtube.force-ssl scope; %s (%s)", what,
                    REAUTH_HINT, exc)
        return True
    log.warning("%s failed: %s", what, exc)
    return False


def _upload_captions(youtube, video_id: str, srt: Path) -> str | None:
    body = {"snippet": {"videoId": video_id, "language": "en", "name": "English",
                        "isDraft": False}}
    try:
        response = youtube.captions().insert(
            part="snippet", body=body,
            media_body=MediaFileUpload(str(srt), mimetype="application/octet-stream")).execute()
        return response["id"]
    except HttpError as exc:
        _warn_failure(f"captions.insert for {video_id}", exc)
        return None


def _list_playlists(youtube) -> dict[str, str]:
    found: dict[str, str] = {}
    token = None
    while True:
        response = youtube.playlists().list(part="snippet", mine=True, maxResults=50,
                                            pageToken=token).execute()
        for item in response.get("items", []):
            found.setdefault(item["snippet"]["title"], item["id"])
        token = response.get("nextPageToken")
        if not token:
            return found


def _create_playlist(youtube, title: str) -> str:
    body = {"snippet": {"title": title, "description": PLAYLIST_DESCRIPTION},
            "status": {"privacyStatus": "public"}}
    return youtube.playlists().insert(part="snippet,status", body=body).execute()["id"]


def _add_to_playlists(youtube, video_id: str, titles, done: list[PlaylistEntry]) -> list[PlaylistEntry]:
    have = {e.playlist_title for e in done if e.video_id == video_id}
    todo = [t for t in titles if t not in have]
    if not todo:
        return done
    entries = list(done)
    try:
        known = _list_playlists(youtube)
        for title in todo:
            playlist_id = known.get(title) or _create_playlist(youtube, title)
            known[title] = playlist_id
            body = {"snippet": {"playlistId": playlist_id,
                                "resourceId": {"kind": "youtube#video", "videoId": video_id}}}
            item = youtube.playlistItems().insert(part="snippet", body=body).execute()
            entries.append(PlaylistEntry(video_id=video_id, playlist_title=title,
                                         playlist_id=playlist_id, item_id=item["id"]))
    except HttpError as exc:
        _warn_failure(f"playlist update for {video_id}", exc)
    return entries


def _watch_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


def _same_run(existing: YouTubeResult, run_id: str) -> bool:
    return existing.run_id == run_id if run_id else existing.run_id is None


def _write_result(episode_dir: Path, result: YouTubeResult) -> None:
    (episode_dir / RESULT_FILE).write_text(result.model_dump_json(indent=2))


def write_site_file(episode_dir: Path, result: YouTubeResult) -> Path | None:
    if result.privacy not in PUBLIC_PRIVACIES:
        log.info("not publishing embed info: video is %s", result.privacy)
        return None
    path = episode_dir / SITE_FILE
    path.write_text(json.dumps({
        "videoId": result.video_id, "url": result.url, "shortId": result.short_id,
        "shortUrl": result.short_url, "privacy": result.privacy}, indent=2))
    return path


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
    lines.append(f"captions: {plan.captions.name if plan.captions else 'none'}")
    lines.append("playlists (video): " + (", ".join(plan.main_playlists) or "none"))
    lines.append(f"playlists (short): {plan.short_playlist or 'none'}")
    return "\n".join(lines)


def _pending(plan: Plan, result: YouTubeResult | None) -> bool:
    if result is None or (plan.short and not result.short_id):
        return True
    if plan.captions and not result.caption_id:
        return True
    titled = {(e.video_id, e.playlist_title) for e in result.playlist_items}
    wanted = [(result.video_id, t) for t in plan.main_playlists]
    if plan.short_playlist and result.short_id:
        wanted.append((result.short_id, plan.short_playlist))
    return any(w not in titled for w in wanted)


def run_upload(plan: Plan, youtube=None, sleep: Callable[[float], None] = time.sleep,
               env: dict[str, str] | None = None) -> YouTubeResult:
    result_path = plan.episode_dir / RESULT_FILE
    existing = YouTubeResult.model_validate(_read_json(result_path)) if result_path.exists() else None
    run_id = (os.environ if env is None else env).get("PIPELINE_RUN_ID", "").strip()
    if existing and not _same_run(existing, run_id):
        log.warning("ignoring youtube_result.json from another run (%s); uploading afresh", existing.run_id)
        existing = None
    if existing and not _pending(plan, existing):
        log.info("already uploaded: %s", existing.url)
        return existing
    if youtube is None:
        youtube = build("youtube", "v3", credentials=credentials_from_env(env),
                        cache_discovery=False)

    if existing:
        result = existing
        log.info("video already uploaded (%s); completing the missing parts", result.url)
    else:
        video_id = _upload_video(youtube, plan.video, plan.privacy, plan.category_id, plan.synthetic, sleep)
        thumb = bool(plan.video.thumbnail) and _set_thumbnail(youtube, video_id, plan.video.thumbnail)
        result = YouTubeResult(
            video_id=video_id, url=_watch_url(video_id), privacy=plan.privacy,
            thumbnail_set=thumb, run_id=run_id or None, uploaded_at=datetime.now(UTC).isoformat(timespec="seconds"))
        _write_result(plan.episode_dir, result)
        log.info("uploaded %s (%s)", result.url, plan.privacy)

    if plan.short and not result.short_id:
        short_id = _upload_video(youtube, plan.short, plan.privacy, plan.category_id, plan.synthetic, sleep)
        result = result.model_copy(update={"short_id": short_id, "short_url": _watch_url(short_id)})
        _write_result(plan.episode_dir, result)
        log.info("uploaded Short %s", result.short_url)

    if plan.captions and not result.caption_id:
        caption_id = _upload_captions(youtube, result.video_id, plan.captions)
        if caption_id:
            result = result.model_copy(update={"caption_id": caption_id})
            _write_result(plan.episode_dir, result)
            log.info("uploaded captions %s", caption_id)

    items = result.playlist_items
    items = _add_to_playlists(youtube, result.video_id, plan.main_playlists, items)
    if plan.short_playlist and result.short_id:
        items = _add_to_playlists(youtube, result.short_id, [plan.short_playlist], items)
    if items != result.playlist_items:
        result = result.model_copy(update={"playlist_items": items})
        _write_result(plan.episode_dir, result)
    return result
