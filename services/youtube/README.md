# newsroom-youtube

Uploads an episode (`video.mp4`, `thumbnail.png`, optional `short.mp4`) to YouTube.

Reads from `<episode-dir>`: `youtube.json` (title, description incl. chapters, tags), `short.json`
(title, description), `guardrails.json` (`needs_review` forces the upload private). Writes
`youtube_result.json`; if it already holds a video id the upload is skipped.

## One-time setup

1. Google Cloud console: create a project and enable **YouTube Data API v3**.
2. OAuth consent screen: user type External, add the `youtube.upload` scope, add yourself as a test
   user, then **publish the app ("In production")**. In "Testing" mode refresh tokens expire after
   7 days.
3. Credentials -> Create credentials -> OAuth client ID -> **Desktop app**. Download the JSON as
   `client_secret.json` outside the repo (it is gitignored here anyway).
4. Run `uv run --native-tls newsroom-youtube auth --client-secrets ~/client_secret.json`, sign in as
   the channel owner and approve. The refresh token is printed (never written to disk).
5. Store `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET` and `YOUTUBE_REFRESH_TOKEN` as SecureString
   parameters in AWS SSM Parameter Store; the task definition injects them as env vars.

## Usage

```bash
newsroom-youtube upload out/2026-12-08 --dry-run   # validate, print plan, no network
newsroom-youtube upload out/2026-12-08
```

Environment: `YOUTUBE_PRIVACY` (`private` default, `unlisted`, `public`), `YOUTUBE_CATEGORY_ID`
(default `25`, News & Politics). Videos are declared not made-for-kids and as containing synthetic
media. Custom thumbnails require a verified channel; a failed thumbnail does not fail the upload.
