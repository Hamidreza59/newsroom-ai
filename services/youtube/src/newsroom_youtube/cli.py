from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from newsroom_youtube import uploader

log = logging.getLogger("newsroom_youtube")

STORE_STEPS = """
Store the credentials (do NOT commit them or write them into the repo), in AWS us-east-1:
  1. AWS console -> Systems Manager -> Parameter Store -> Create parameter
  2. Tier: Standard, Type: SecureString, KMS key: default (alias/aws/ssm)
  3. Create one parameter per name:
       /newsroom/youtube/client_id      (value: client_id from the client secrets JSON)
       /newsroom/youtube/client_secret  (value: client_secret from the client secrets JSON)
       /newsroom/youtube/refresh_token  (value: the refresh token printed above)
     (CloudShell is fine as an alternative to the console.)
The pipeline injects them as YOUTUBE_CLIENT_ID / YOUTUBE_CLIENT_SECRET / YOUTUBE_REFRESH_TOKEN.
For local runs, export those three variables instead.

Reminder: the Google OAuth consent screen must be "In production" (not "Testing"),
otherwise the refresh token expires after 7 days.
"""


def cmd_auth(args: argparse.Namespace) -> None:
    from google_auth_oauthlib.flow import InstalledAppFlow

    secrets = Path(args.client_secrets)
    if not secrets.is_file():
        sys.exit(f"client secrets file not found: {secrets}")
    flow = InstalledAppFlow.from_client_secrets_file(str(secrets), uploader.SCOPES)
    creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
    if not creds.refresh_token:
        sys.exit("Google returned no refresh token; revoke the app's access in your Google "
                 "account and run auth again")
    print(f"\nYOUTUBE_REFRESH_TOKEN={creds.refresh_token}\n{STORE_STEPS}")


def push_site_file(path: Path, bucket: str, site_prefix: str = "out", s3=None) -> str:
    if s3 is None:
        import boto3

        s3 = boto3.client("s3")
    key = f"{site_prefix}/{path.parent.name}/{path.name}"
    s3.upload_file(str(path), bucket, key)
    return key


def cmd_upload(args: argparse.Namespace) -> None:
    episode_dir = Path(args.episode_dir)
    try:
        plan = uploader.build_plan(episode_dir)
        if args.dry_run:
            print(uploader.describe(plan))
            missing = [v for v in uploader.CREDENTIAL_VARS if not os.environ.get(v)]
            print("credentials: " + (f"missing {', '.join(missing)}" if missing else "present"))
            return
        result = uploader.run_upload(plan)
    except uploader.UploadError as exc:
        sys.exit(f"error: {exc}")
    print(result.url)
    site_file = uploader.write_site_file(episode_dir, result)
    if site_file and (bucket := os.environ.get("CONTENT_BUCKET")):
        try:
            log.info("published %s", push_site_file(site_file, bucket))
        except Exception as exc:  # noqa: BLE001
            log.warning("site embed not published: %s; deploy the latest infra", exc)


def main() -> None:
    parser = argparse.ArgumentParser(prog="newsroom-youtube", description="YouTube uploader")
    sub = parser.add_subparsers(dest="command", required=True)
    auth = sub.add_parser("auth", help="one-time OAuth flow that prints a refresh token")
    auth.add_argument("--client-secrets", required=True, help="Desktop OAuth client JSON")
    auth.set_defaults(func=cmd_auth)
    up = sub.add_parser("upload", help="upload an episode's video, thumbnail and Short")
    up.add_argument("episode_dir", help="episode directory, e.g. out/2026-12-08")
    up.add_argument("--dry-run", action="store_true", help="validate and print, no network")
    up.set_defaults(func=cmd_upload)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)-22s %(message)s",
                        datefmt="%H:%M:%S")
    args.func(args)


if __name__ == "__main__":
    main()
