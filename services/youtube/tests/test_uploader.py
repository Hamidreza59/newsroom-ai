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


class Exec:
    def __init__(self, value=None, error=None):
        self.value, self.error = value, error

    def execute(self):
        if self.error:
            raise self.error
        return self.value


class FakeYouTube:
    def __init__(self, failures=(), thumb_error=None, existing=(), caption_error=None,
                 playlist_error=None):
        self.inserts, self.thumbs, self.failures, self.thumb_error = [], [], list(failures), thumb_error
        self.captions_calls, self.created, self.items = [], [], []
        self.pages = [list(existing)]
        self.caption_error, self.playlist_error = caption_error, playlist_error

    def captions(self):
        return SimpleNamespace(insert=self._caption_insert)

    def _caption_insert(self, part, body, media_body):
        self.captions_calls.append((part, body, media_body.mimetype()))
        return Exec({"id": "cap1"}, self.caption_error)

    def playlists(self):
        return SimpleNamespace(list=self._pl_list, insert=self._pl_insert)

    def _pl_list(self, part, mine, maxResults, pageToken=None):
        assert part == "snippet" and mine is True and maxResults == 50
        index = int(pageToken or 0)
        page = self.pages[index]
        out = {"items": [{"id": f"pl-{t}", "snippet": {"title": t}} for t in page]}
        if index + 1 < len(self.pages):
            out["nextPageToken"] = str(index + 1)
        return Exec(out, self.playlist_error)

    def _pl_insert(self, part, body):
        self.created.append(body)
        return Exec({"id": f"pl-{body['snippet']['title']}"})

    def playlistItems(self):
        return SimpleNamespace(insert=self._item_insert)

    def _item_insert(self, part, body):
        self.items.append(body["snippet"])
        return Exec({"id": f"item{len(self.items)}"})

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


def run_in(d, yt, run_id=None):
    env = {"PIPELINE_RUN_ID": run_id} if run_id else {}
    plan = uploader.build_plan(d, env)
    return uploader.run_upload(plan, youtube=yt, sleep=lambda _: None, env=env)


def test_result_records_run_id(episode):
    result = run_in(episode, FakeYouTube(), "exec-a")
    assert result.run_id == "exec-a"
    assert json.loads((episode / "youtube_result.json").read_text())["run_id"] == "exec-a"


def test_same_run_id_skips(episode):
    run_in(episode, FakeYouTube(), "exec-a")
    yt = FakeYouTube()
    assert run_in(episode, yt, "exec-a").video_id == "vid1" and yt.inserts == []


def test_different_run_id_uploads_again(episode):
    run_in(episode, FakeYouTube(), "exec-a")
    yt = FakeYouTube()
    result = run_in(episode, yt, "exec-b")
    assert len(yt.inserts) == 1 and result.run_id == "exec-b"


def test_legacy_result_without_run_id_is_stale_in_pipeline(episode):
    run_in(episode, FakeYouTube())
    yt = FakeYouTube()
    run_in(episode, yt, "exec-a")
    assert len(yt.inserts) == 1


def test_local_run_without_run_id_keeps_skipping(episode):
    run_in(episode, FakeYouTube())
    yt = FakeYouTube()
    assert run_in(episode, yt).run_id is None and yt.inserts == []


def test_local_run_ignores_result_from_a_pipeline_run(episode):
    run_in(episode, FakeYouTube(), "exec-a")
    yt = FakeYouTube()
    run_in(episode, yt)
    assert len(yt.inserts) == 1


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


MAIN = uploader.DEFAULT_PLAYLIST
SHORTS = uploader.DEFAULT_SHORTS_PLAYLIST


def add_extras(d):
    (d / "captions.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nhi\n")
    (d / "episode.json").write_text(json.dumps({"scenes": [
        {"type": "coldopen", "category": None}, {"type": "market", "category": None},
        {"type": "news", "category": "AI"}, {"type": "news", "category": "Tech"},
        {"type": "explainer", "category": "AI"}, {"type": "quiz", "category": None}]}))


def test_captions_inserted(episode):
    add_extras(episode)
    yt = FakeYouTube()
    _, result = run(episode, yt)
    part, body, mime = yt.captions_calls[0]
    assert part == "snippet" and mime == "application/octet-stream"
    assert body == {"snippet": {"videoId": "vid1", "language": "en", "name": "English",
                                "isDraft": False}}
    assert result.caption_id == "cap1"
    assert json.loads((episode / "youtube_result.json").read_text())["caption_id"] == "cap1"


def test_playlists_find_or_create_and_topics(episode):
    add_extras(episode)
    add_short(episode)
    yt = FakeYouTube(existing=[MAIN])
    _, result = run(episode, yt)
    created = [b["snippet"]["title"] for b in yt.created]
    assert created == ["Bits & Bulls — Markets", "Bits & Bulls — AI News",
                       "Bits & Bulls — Tech News", SHORTS]
    assert all(b["status"]["privacyStatus"] == "public" and "Aeqora LLC" in b["snippet"]["description"]
               for b in yt.created)
    assert [(i["resourceId"]["videoId"], i["playlistId"]) for i in yt.items][:2] == [
        ("vid1", f"pl-{MAIN}"), ("vid1", "pl-Bits & Bulls — Markets")]
    assert yt.items[-1]["resourceId"]["videoId"] == "vid2"
    assert {(e.video_id, e.playlist_title) for e in result.playlist_items} >= {
        ("vid1", MAIN), ("vid2", SHORTS)}


def test_playlist_lookup_paginates(episode):
    yt = FakeYouTube()
    yt.pages = [["a"], [MAIN]]
    run(episode, yt)
    assert yt.created == []


def test_toggles_off(episode):
    add_extras(episode)
    yt = FakeYouTube()
    plan, _ = run(episode, yt, {"YOUTUBE_CAPTIONS": "false", "YOUTUBE_PLAYLISTS": "0"})
    assert plan.captions is None and plan.main_playlists == ()
    assert yt.captions_calls == [] and yt.items == [] and yt.created == []
    with pytest.raises(uploader.UploadError, match="YOUTUBE_CAPTIONS"):
        uploader.build_plan(episode, {"YOUTUBE_CAPTIONS": "maybe"})


def test_scope_error_warns_without_failing(episode, caplog):
    add_extras(episode)
    err = HttpError(SimpleNamespace(status=403, reason="Forbidden"),
                    b'{"error": {"errors": [{"reason": "insufficientPermissions"}]}}')
    yt = FakeYouTube(caption_error=err, playlist_error=err)
    _, result = run(episode, yt)
    assert result.video_id == "vid1" and result.caption_id is None and result.playlist_items == []
    assert "re-run `newsroom-youtube auth` and update /newsroom/youtube/refresh_token in SSM " \
        "Parameter Store" in caplog.text


def test_other_errors_warn_without_failing(episode, caplog):
    add_extras(episode)
    yt = FakeYouTube(caption_error=http_error(500), playlist_error=http_error(403))
    _, result = run(episode, yt)
    assert result.video_id == "vid1" and result.caption_id is None
    assert "captions.insert" in caplog.text and "playlist update" in caplog.text


def test_partial_rerun_only_missing_parts(episode):
    add_extras(episode)
    run(episode, FakeYouTube(caption_error=http_error(403), playlist_error=http_error(403)))
    yt = FakeYouTube(existing=[MAIN])
    _, result = run(episode, yt)
    assert yt.inserts == [] and yt.thumbs == []
    assert result.caption_id == "cap1" and len(yt.captions_calls) == 1
    again = FakeYouTube()
    _, result = run(episode, again)
    assert again.captions_calls == [] and again.items == [] and again.inserts == []
    assert len(result.playlist_items) == 4


def test_dry_run_lists_captions_and_playlists(episode, monkeypatch, capsys):
    add_extras(episode)
    add_short(episode)
    for var in uploader.CREDENTIAL_VARS:
        monkeypatch.delenv(var, raising=False)
    cli.cmd_upload(SimpleNamespace(episode_dir=str(episode), dry_run=True))
    out = capsys.readouterr().out
    assert "captions: captions.srt" in out
    assert f"{MAIN}, Bits & Bulls — Markets, Bits & Bulls — AI News" in out
    assert f"playlists (short): {SHORTS}" in out


def test_auth_scopes():
    assert uploader.SCOPES == ["https://www.googleapis.com/auth/youtube.upload",
                               "https://www.googleapis.com/auth/youtube.force-ssl"]


def site_file(episode, privacy, short=False):
    if short:
        add_short(episode)
    _, result = run(episode, FakeYouTube(), {"YOUTUBE_PRIVACY": privacy})
    return result, uploader.write_site_file(episode, result)


@pytest.mark.parametrize("privacy", ["public", "unlisted"])
def test_site_file_written_for_public_and_unlisted(episode, privacy):
    _, path = site_file(episode, privacy, short=True)
    assert json.loads(path.read_text()) == {
        "videoId": "vid1", "url": "https://www.youtube.com/watch?v=vid1", "shortId": "vid2",
        "shortUrl": "https://www.youtube.com/watch?v=vid2", "privacy": privacy}


def test_site_file_never_written_for_private(episode):
    _, path = site_file(episode, "private")
    assert path is None and not (episode / uploader.SITE_FILE).exists()


def test_review_forced_private_writes_no_site_file(episode):
    (episode / "guardrails.json").write_text(json.dumps({"needs_review": True}))
    _, path = site_file(episode, "public")
    assert path is None


def test_push_site_file_key(episode):
    _, path = site_file(episode, "public")
    pushed = []
    s3 = SimpleNamespace(upload_file=lambda f, b, k: pushed.append((f, b, k)))
    assert cli.push_site_file(path, "bkt", s3=s3) == "out/2026-12-08/youtube_embed.json"
    assert pushed == [(str(path), "bkt", "out/2026-12-08/youtube_embed.json")]


def test_site_push_failure_is_a_warning_not_fatal(episode, monkeypatch, caplog, capsys):
    run(episode, FakeYouTube(), {"YOUTUBE_PRIVACY": "public"})
    monkeypatch.setenv("CONTENT_BUCKET", "bkt")
    monkeypatch.setenv("YOUTUBE_PRIVACY", "public")
    monkeypatch.setattr(uploader, "build", lambda *a, **k: FakeYouTube())
    monkeypatch.setattr(uploader, "credentials_from_env", lambda env=None: None)

    def denied(*a, **k):
        raise RuntimeError("AccessDenied")
    monkeypatch.setattr(cli, "push_site_file", denied)
    cli.cmd_upload(SimpleNamespace(episode_dir=str(episode), dry_run=False))
    assert "site embed not published: AccessDenied; deploy the latest infra" in caplog.text
    assert "youtube.com/watch" in capsys.readouterr().out
