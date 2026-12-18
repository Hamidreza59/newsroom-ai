from __future__ import annotations

import argparse
import fnmatch
import logging
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

log = logging.getLogger("newsroom_step")

STATE_KEY = "state/newsroom.db"
SITE_EXCLUDES = ("*.wav", "*.mp4")
SITE_FILES = ("episode.json", "thumbnail.png", "script.md")
PULLS = ("episodes", "web")
PUSHES = ("episodes", "site")

Snapshot = dict[str, tuple[int, int]]


def list_keys(s3, bucket: str, prefix: str) -> list[str]:
    keys: list[str] = []
    token = None
    while True:
        kwargs = {"Bucket": bucket, "Prefix": prefix}
        if token:
            kwargs["ContinuationToken"] = token
        page = s3.list_objects_v2(**kwargs)
        keys += [obj["Key"] for obj in page.get("Contents", [])]
        token = page.get("NextContinuationToken")
        if not token:
            return keys


def download_prefix(s3, bucket: str, prefix: str, dest: Path) -> int:
    count = 0
    for key in list_keys(s3, bucket, prefix):
        rel = key[len(prefix):]
        if not rel or rel.endswith("/"):
            continue
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        s3.download_file(bucket, key, str(target))
        count += 1
    return count


def delete_prefix(s3, bucket: str, prefix: str) -> int:
    keys = list_keys(s3, bucket, prefix)
    for i in range(0, len(keys), 1000):
        resp = s3.delete_objects(Bucket=bucket,
                                 Delete={"Objects": [{"Key": k} for k in keys[i:i + 1000]], "Quiet": True})
        if resp.get("Errors"):
            raise RuntimeError(f"failed to delete {len(resp['Errors'])} objects under {prefix}")
    return len(keys)


def snapshot(root: Path) -> Snapshot:
    snap: Snapshot = {}
    if root.is_dir():
        for path in root.rglob("*"):
            if path.is_file():
                st = path.stat()
                snap[path.relative_to(root).as_posix()] = (st.st_size, st.st_mtime_ns)
    return snap


def upload_changed(s3, bucket: str, root: Path, prefix: str, before: Snapshot,
                   excludes: tuple[str, ...] = ()) -> int:
    count = 0
    for rel, sig in snapshot(root).items():
        if before.get(rel) == sig or any(fnmatch.fnmatch(rel, pat) for pat in excludes):
            continue
        s3.upload_file(str(root / rel), bucket, f"{prefix}{rel}")
        count += 1
    return count


def upload_site_files(s3, bucket: str, root: Path, prefix: str) -> int:
    count = 0
    for name in SITE_FILES:
        if (root / name).is_file():
            s3.upload_file(str(root / name), bucket, f"{prefix}{name}")
            count += 1
    return count


def restore_state(s3, bucket: str, data_dir: Path) -> bool:
    if STATE_KEY not in list_keys(s3, bucket, STATE_KEY):
        return False
    data_dir.mkdir(parents=True, exist_ok=True)
    s3.download_file(bucket, STATE_KEY, str(data_dir / "newsroom.db"))
    return True


def save_state(s3, bucket: str, data_dir: Path) -> bool:
    db = data_dir / "newsroom.db"
    if not db.is_file():
        return False
    s3.upload_file(str(db), bucket, STATE_KEY)
    return True


def run_step(s3, bucket: str, date: str, out_dir: Path, data_dir: Path, pulls: list[str],
             pushes: list[str], state: bool, command: list[str], site_prefix: str = "out", fresh: bool = False) -> int:
    episode = out_dir / date
    web = out_dir / "web"
    if fresh:
        log.info("fresh run: deleted %d objects under episodes/%s/", delete_prefix(s3, bucket, f"episodes/{date}/"), date)
        pulls = [p for p in pulls if p != "episodes"]
    if "episodes" in pulls:
        log.info("pulled %d files for %s", download_prefix(s3, bucket, f"episodes/{date}/", episode), date)
    if "web" in pulls:
        download_prefix(s3, bucket, f"{site_prefix}/web/", web)
    if state:
        log.info("state restored: %s", restore_state(s3, bucket, data_dir))
    before_episode, before_web = snapshot(episode), snapshot(web)
    before_db = snapshot(data_dir).get("newsroom.db")

    try:
        code = subprocess.run(command, check=False).returncode
    except OSError as exc:
        log.error("cannot run %s: %s", command[0], exc)
        code = 127

    failed = False
    try:
        if "episodes" in pushes:
            upload_changed(s3, bucket, episode, f"episodes/{date}/", before_episode)
        if "site" in pushes:
            upload_site_files(s3, bucket, episode, f"{site_prefix}/{date}/")
            upload_changed(s3, bucket, episode, f"{site_prefix}/{date}/", before_episode, SITE_EXCLUDES)
            upload_changed(s3, bucket, web, f"{site_prefix}/web/", before_web)
        if state and snapshot(data_dir).get("newsroom.db") != before_db:
            save_state(s3, bucket, data_dir)
    except Exception:
        log.exception("upload failed")
        failed = True
    return code or (1 if failed else 0)


def _today() -> str:
    return datetime.now(ZoneInfo("America/New_York")).date().isoformat()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="newsroom-step",
        description="Pull inputs from S3, run a command, push changed outputs back (always).",
        epilog="The command may contain {date}. Use -- before the command.",
    )
    p.add_argument("--date", default=os.environ.get("DATE") or _today())
    p.add_argument("--pull", action="append", choices=PULLS, default=[])
    p.add_argument("--push", action="append", choices=PUSHES, default=[])
    p.add_argument("--site-prefix", default="out", help="S3 prefix for site content (demo runs use demo)")
    p.add_argument("--state", action="store_true", help="restore and save state/newsroom.db")
    p.add_argument("--fresh", action="store_true",
                   help="delete episodes/<date>/ in S3 before running; no episode pull")
    p.add_argument("command", nargs=argparse.REMAINDER)
    return p


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    args = build_parser().parse_args(argv)
    raw = args.command[1:] if args.command[:1] == ["--"] else args.command
    command = [c.replace("{date}", args.date) for c in raw]
    if not command:
        sys.exit("no command given; use: newsroom-step [options] -- <command...>")
    out_dir = Path(os.environ.get("OUT_DIR", "out"))
    data_dir = Path(os.environ.get("DATA_DIR", "data"))
    if os.environ.get("SKIP_S3", "").lower() == "true":
        sys.exit(subprocess.run(command, check=False).returncode)
    bucket = os.environ.get("CONTENT_BUCKET")
    if not bucket:
        sys.exit("CONTENT_BUCKET is required unless SKIP_S3=true")
    import boto3

    s3 = boto3.client("s3")
    sys.exit(run_step(s3, bucket, args.date, out_dir, data_dir, args.pull, args.push,
                      args.state, command, args.site_prefix, args.fresh))
