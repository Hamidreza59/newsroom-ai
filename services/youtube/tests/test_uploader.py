import json
from types import SimpleNamespace

import pytest
from googleapiclient.errors import HttpError
from newsroom_youtube import cli, uploader


class FakeRequest:
    def __init__(self, video_id, failures=()):
        self.video_id, self.failures = video_id, list(failures)

    def next_chunk(self):
        if self.failures:
            raise self.failures.pop(0)
        return None, {"id": self.video_id}


class FakeYouTube:
    def __init__(self, failures=(), thumb_error=None):
        self.inserts, self.thumbs, self.failures, self.thumb_error = [], [], list(failures), thumb_error

    def videos(self):
        return SimpleNamespace(insert=self._insert)

    def thumbnails(self):
        return SimpleNamespace(set=self._set)

    def _insert(self, part, body, media_body):
        self.inserts.append(body)
        return FakeRequest(f"vid{len(self.inserts)}", self.failures)

    def _set(self, videoId, media_body):
        self.thumbs.append(videoId)
        err = self.thumb_error

        def execute():
            if err:
                raise err
        return SimpleNamespace(execute=execute)


def http_error(status):
    return HttpError(SimpleNamespace(status=status, reason="x"), b"{}")


@pytest.fixture
def episode(tmp_path):
    d = tmp_path / "2026-12-08"
    d.mkdir()
    (d / "video.mp4").write_bytes(b"v")
    (d / "thumbnail.png").write_bytes(b"t")
    (d / "guardrails.json").write_text(json.dumps({"needs_review": False}))
    (d / "youtube.json").write_text(json.dumps(
        {"title": "Big day <b>", "description": "Chapters\n0:00 Intro", "tags": ["ai", "news"]}))
    return d


def add_short(d, title="Top story"):
    (d / "short.mp4").write_bytes(b"s")
    (d / "short.json").write_text(json.dumps({"title": title, "description": "short desc"}))


def run(d, yt, env=None):
    plan = uploader.build_plan(d, env or {})
    return plan, uploader.run_upload(plan, youtube=yt, sleep=lambda _: None)


def test_metadata_mapping(episode):
    yt = FakeYouTube()
    _, result = run(episode, yt)
    body = yt.inserts[0]
    assert body["snippet"] == {"title": "Big day b", "description": "Chapters\n0:00 Intro",
                               "tags": ["ai", "news"], "categoryId": "25"}
    assert body["status"] == {"privacyStatus": "private", "selfDeclaredMadeForKids": False,
                              "containsSyntheticMedia": True}
    assert yt.thumbs == ["vid1"]
    assert result.url == "https://www.youtube.com/watch?v=vid1" and result.thumbnail_set
    assert json.loads((episode / "youtube_result.json").read_text())["video_id"] == "vid1"


def test_privacy_from_env_and_invalid(episode):
    assert uploader.build_plan(episode, {"YOUTUBE_PRIVACY": "unlisted"}).privacy == "unlisted"
    with pytest.raises(uploader.UploadError, match="YOUTUBE_PRIVACY"):
        uploader.build_plan(episode, {"YOUTUBE_PRIVACY": "secret"})


def test_review_forces_private(episode, caplog):
    (episode / "guardrails.json").write_text(json.dumps({"needs_review": True}))
    plan, result = run(episode, FakeYouTube(), {"YOUTUBE_PRIVACY": "public"})
    assert plan.forced_private and result.privacy == "private"
    assert "needs human review" in caplog.text


def test_missing_guardrails_forces_private(episode, caplog):
    (episode / "guardrails.json").unlink()
    plan = uploader.build_plan(episode, {"YOUTUBE_PRIVACY": "public"})
    assert plan.privacy == "private" and plan.forced_private
    assert "guardrails.json flagged or missing" in caplog.text


def test_synthetic_media_flag(episode):
    for raw, expected in (("false", False), ("0", False), ("true", True), ("1", True)):
        yt = FakeYouTube()
        plan = uploader.build_plan(episode, {"YOUTUBE_SYNTHETIC_MEDIA": raw})
        (episode / "youtube_result.json").unlink(missing_ok=True)
        uploader.run_upload(plan, youtube=yt, sleep=lambda _: None)
        assert yt.inserts[0]["status"]["containsSyntheticMedia"] is expected
    with pytest.raises(uploader.UploadError, match="YOUTUBE_SYNTHETIC_MEDIA"):
        uploader.build_plan(episode, {"YOUTUBE_SYNTHETIC_MEDIA": "maybe"})


def test_clean_guardrails_keeps_requested_privacy(episode):
    (episode / "guardrails.json").write_text(json.dumps({"needs_review": False}))
    assert uploader.build_plan(episode, {"YOUTUBE_PRIVACY": "public"}).privacy == "public"


def test_idempotent_skip(episode):
    run(episode, FakeYouTube())
    yt = FakeYouTube()
    _, result = run(episode, yt)
    assert yt.inserts == [] and result.video_id == "vid1"


def test_short_uploaded_with_suffix(episode):
    add_short(episode)
    yt = FakeYouTube()
    _, result = run(episode, yt)
    assert yt.inserts[1]["snippet"]["title"] == "Top story #Shorts"
    assert result.short_id == "vid2" and result.short_url.endswith("vid2")


def test_short_suffix_not_duplicated():
    assert uploader.short_title("Top #shorts") == "Top #shorts"
    assert len(uploader.short_title("x" * 120)) <= 100


def test_rerun_uploads_only_missing_short(episode):
    run(episode, FakeYouTube())
    add_short(episode)
    yt = FakeYouTube()
    _, result = run(episode, yt)
    assert len(yt.inserts) == 1 and result.video_id == "vid1" and result.short_id == "vid1"


def test_retry_on_5xx_then_success(episode):
    yt = FakeYouTube(failures=[http_error(503), ConnectionResetError()])
    _, result = run(episode, yt)
    assert result.video_id == "vid1"


def test_no_retry_on_4xx(episode):
    with pytest.raises(HttpError):
        run(episode, FakeYouTube(failures=[http_error(403)]))


def test_thumbnail_failure_is_not_fatal(episode):
    _, result = run(episode, FakeYouTube(thumb_error=http_error(403)))
    assert result.video_id == "vid1" and not result.thumbnail_set


def test_dry_run_makes_no_network_calls(episode, monkeypatch, capsys):
    add_short(episode)
    monkeypatch.setattr(uploader, "build", lambda *a, **k: pytest.fail("network"))
    for var in uploader.CREDENTIAL_VARS:
        monkeypatch.delenv(var, raising=False)
    cli_args = SimpleNamespace(episode_dir=str(episode), dry_run=True)
    cli.cmd_upload(cli_args)
    out = capsys.readouterr().out
    assert "Top story #Shorts" in out and "missing YOUTUBE_CLIENT_ID" in out
    assert not (episode / "youtube_result.json").exists()


def test_missing_credentials(episode, monkeypatch):
    for var in uploader.CREDENTIAL_VARS:
        monkeypatch.delenv(var, raising=False)
    plan = uploader.build_plan(episode, {})
    with pytest.raises(uploader.UploadError, match="YOUTUBE_REFRESH_TOKEN"):
        uploader.run_upload(plan)
    with pytest.raises(SystemExit, match="missing credentials"):
        cli.cmd_upload(SimpleNamespace(episode_dir=str(episode), dry_run=False))


def test_missing_files(tmp_path):
    with pytest.raises(uploader.UploadError, match="not found"):
        uploader.build_plan(tmp_path / "nope", {})
    d = tmp_path / "e"
    d.mkdir()
    with pytest.raises(uploader.UploadError, match="video.mp4"):
        uploader.build_plan(d, {})
