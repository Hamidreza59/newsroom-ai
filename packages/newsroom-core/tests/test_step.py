import sys
from pathlib import Path

from newsroom_core import step


class FakeS3:
    def __init__(self, objects: dict[str, bytes] | None = None):
        self.objects = dict(objects or {})

    def list_objects_v2(self, Bucket, Prefix, ContinuationToken=None):
        keys = sorted(k for k in self.objects if k.startswith(Prefix))
        return {"Contents": [{"Key": k} for k in keys]}

    def download_file(self, bucket, key, filename):
        Path(filename).write_bytes(self.objects[key])

    def delete_objects(self, Bucket, Delete):
        assert len(Delete["Objects"]) <= 1000
        for obj in Delete["Objects"]:
            del self.objects[obj["Key"]]
        return {}

    def upload_file(self, filename, bucket, key):
        self.objects[key] = Path(filename).read_bytes()


def run(s3, tmp_path, command, **kwargs):
    opts = {"pulls": [], "pushes": [], "state": False}
    opts.update(kwargs)
    return step.run_step(s3, "b", "2026-12-08", tmp_path / "out", tmp_path / "data",
                         opts["pulls"], opts["pushes"], opts["state"], command,
                         fresh=opts.get("fresh", False))


def py(code: str) -> list[str]:
    return [sys.executable, "-c", code]


def test_pulls_episode_runs_and_pushes_only_new_files(tmp_path):
    s3 = FakeS3({"episodes/2026-12-08/package.json": b"{}", "episodes/2026-12-09/x": b"no"})
    code = run(s3, tmp_path, py(
        f"import pathlib; d=pathlib.Path(r'{tmp_path}/out/2026-12-08');"
        "assert (d/'package.json').read_text()=='{}'; (d/'episode.json').write_text('e')"),
        pulls=["episodes"], pushes=["episodes"])
    assert code == 0
    assert s3.objects["episodes/2026-12-08/episode.json"] == b"e"
    assert s3.objects["episodes/2026-12-08/package.json"] == b"{}"
    assert "episodes/2026-12-09/x" in s3.objects


def test_uploads_even_when_the_command_fails_and_keeps_the_exit_code(tmp_path):
    s3 = FakeS3()
    code = run(s3, tmp_path, py(
        f"import pathlib,sys; d=pathlib.Path(r'{tmp_path}/out/2026-12-08'); d.mkdir(parents=True);"
        "(d/'partial.json').write_text('p'); sys.exit(3)"), pushes=["episodes"])
    assert code == 3
    assert s3.objects["episodes/2026-12-08/partial.json"] == b"p"


def test_missing_command_fails_with_127(tmp_path):
    assert run(FakeS3(), tmp_path, ["definitely-not-a-command-xyz"]) == 127


def test_site_push_excludes_media_and_includes_feed(tmp_path):
    s3 = FakeS3({"out/web/index.json": b"old"})
    code = run(s3, tmp_path, py(
        f"import pathlib; o=pathlib.Path(r'{tmp_path}/out'); d=o/'2026-12-08';"
        "(d/'web').mkdir(parents=True); (d/'web'/'post.json').write_text('p');"
        "(d/'video.mp4').write_text('v'); (d/'a.wav').write_text('w');"
        "(d/'thumbnail.png').write_text('t'); (o/'web'/'index.json').write_text('new')"),
        pulls=["web"], pushes=["site"])
    assert code == 0
    assert s3.objects["out/web/index.json"] == b"new"
    assert s3.objects["out/2026-12-08/web/post.json"] == b"p"
    assert "out/2026-12-08/thumbnail.png" in s3.objects
    assert "out/2026-12-08/video.mp4" not in s3.objects
    assert "out/2026-12-08/a.wav" not in s3.objects


def test_state_is_restored_and_saved_only_when_changed(tmp_path):
    s3 = FakeS3({"state/newsroom.db": b"v1"})
    code = run(s3, tmp_path, py(
        f"import pathlib; p=pathlib.Path(r'{tmp_path}/data/newsroom.db');"
        "assert p.read_bytes()==b'v1'; p.write_bytes(b'v2')"), state=True)
    assert code == 0
    assert s3.objects["state/newsroom.db"] == b"v2"


def test_state_absent_is_fine(tmp_path):
    assert run(FakeS3(), tmp_path, py("pass"), state=True) == 0


def test_main_substitutes_date_and_skips_s3(monkeypatch, tmp_path):
    marker = tmp_path / "m.txt"
    monkeypatch.setenv("SKIP_S3", "true")
    monkeypatch.delenv("CONTENT_BUCKET", raising=False)
    try:
        step.main(["--date", "2026-01-02", "--", sys.executable, "-c",
                   f"import pathlib; pathlib.Path(r'{marker}').write_text('{{date}}')"])
    except SystemExit as exc:
        assert exc.code == 0
    assert marker.read_text() == "2026-01-02"


def test_demo_site_prefix_never_touches_out(tmp_path):
    s3 = FakeS3({"demo/web/index.json": b"old", "out/web/index.json": b"live"})
    code = step.run_step(
        s3, "b", "2026-12-08", tmp_path / "out", tmp_path / "data", ["web"], ["site"],
        False, py(
            f"import pathlib; o=pathlib.Path(r'{tmp_path}/out'); d=o/'2026-12-08'/'web';"
            "d.mkdir(parents=True); (d/'post.json').write_text('p');"
            "assert (o/'web'/'index.json').read_text()=='old'; (o/'web'/'index.json').write_text('new')"),
        site_prefix="demo")
    assert code == 0
    assert s3.objects["demo/web/index.json"] == b"new"
    assert s3.objects["demo/2026-12-08/web/post.json"] == b"p"
    assert s3.objects["out/web/index.json"] == b"live"
    assert not [k for k in s3.objects if k.startswith("out/2026")]


def test_fresh_deletes_only_the_date_prefix_and_does_not_pull(tmp_path):
    s3 = FakeS3({"episodes/2026-12-08/youtube_result.json": b"stale",
                 "episodes/2026-12-08/a/b.json": b"x",
                 "episodes/2026-12-09/keep": b"k", "state/newsroom.db": b"db"})
    code = run(s3, tmp_path, py(
        f"import pathlib; d=pathlib.Path(r'{tmp_path}/out/2026-12-08');"
        "assert not d.exists() or not any(d.iterdir()); d.mkdir(parents=True, exist_ok=True);"
        "(d/'episode.json').write_text('new')"),
        pulls=["episodes"], pushes=["episodes"], fresh=True)
    assert code == 0
    assert set(s3.objects) == {"episodes/2026-12-08/episode.json", "episodes/2026-12-09/keep",
                               "state/newsroom.db"}


def test_fresh_batches_deletes_over_1000_keys(tmp_path):
    s3 = FakeS3({f"episodes/2026-12-08/f{i}": b"x" for i in range(2500)})
    assert step.delete_prefix(s3, "b", "episodes/2026-12-08/") == 2500
    assert s3.objects == {}


def test_fresh_flag_parses():
    assert step.build_parser().parse_args(["--fresh", "--", "true"]).fresh is True
    assert step.build_parser().parse_args(["--", "true"]).fresh is False


def test_site_push_includes_pulled_unchanged_site_files(tmp_path):
    s3 = FakeS3({"episodes/2026-12-08/episode.json": b"e", "episodes/2026-12-08/thumbnail.png": b"t",
                 "episodes/2026-12-08/package.json": b"{}"})
    code = run(s3, tmp_path, py("pass"), pulls=["episodes"], pushes=["site"])
    assert code == 0
    assert s3.objects["out/2026-12-08/episode.json"] == b"e"
    assert s3.objects["out/2026-12-08/thumbnail.png"] == b"t"
    assert "out/2026-12-08/package.json" not in s3.objects
