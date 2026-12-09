# newsroom-youtube

Uploads an episode (`video.mp4`, `thumbnail.png`, optional `short.mp4`) to YouTube.

Reads from `<episode-dir>`: `youtube.json` (title, description incl. chapters, tags), `short.json`
(title, description), `guardrails.json` (`needs_review` forces the upload private). Writes
`youtube_result.json`; if it already holds a video id the upload is skipped.

## One-time setup

1. Google Cloud console: create a project and enable **YouTube Data API v3**.
2. OAuth consent screen: user type External, add the `youtube.upload` and `youtube.force-ssl` scopes, add yourself as a test
   user, then **publish the app ("In production")**. In "Testing" mode refresh tokens expire after
   7 days.
3. Credentials -> Create credentials -> OAuth client ID -> **Desktop app**. Download the JSON as
   `client_secret.json` outside the repo (it is gitignored here anyway).
4. Run `uv run --native-tls newsroom-youtube auth --client-secrets ~/client_secret.json`, sign in as
   the channel owner and approve. The refresh token is printed (never written to disk).
5. AWS console (us-east-1) -> Systems Manager -> Parameter Store -> Create parameter. Standard
   tier, type SecureString, default KMS key, one parameter per name:
   `/newsroom/youtube/client_id`, `/newsroom/youtube/client_secret`,
   `/newsroom/youtube/refresh_token` (CloudShell works as an alternative to the console). The
   pipeline injects them as `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET` and
   `YOUTUBE_REFRESH_TOKEN`.

## Usage

```bash
newsroom-youtube upload out/2026-12-08 --dry-run   # validate, print plan, no network
newsroom-youtube upload out/2026-12-08
```

Environment: `YOUTUBE_PRIVACY` (`private` default, `unlisted`, `public`), `YOUTUBE_CATEGORY_ID`
(default `25`, News & Politics). `YOUTUBE_SYNTHETIC_MEDIA` (`true` default, or `false`) sets `containsSyntheticMedia`. Videos are
declared not made-for-kids. A missing `guardrails.json` forces private. Custom thumbnails require a verified channel; a failed thumbnail does not fail the upload.

## Captions and playlists

After the video upload, `captions.srt` (written by the voice service) is uploaded as English
captions, and the episode is added to channel playlists, created as public if missing (matched by
exact title):

- `YOUTUBE_PLAYLIST` (default `Bits & Bulls — Daily Market Wrap`) for the video.
- `YOUTUBE_SHORTS_PLAYLIST` (default `Bits & Bulls Shorts`) for the Short.
- One topic playlist per track in the `episode.json` scenes: `Bits & Bulls — Markets` when a market
  scene exists, plus `Bits & Bulls — <AI|Tech|Biotech> News` for each scene `category` present.

Toggles: `YOUTUBE_CAPTIONS` and `YOUTUBE_PLAYLISTS` (default `true`; `true/false/1/0`). Failures
(missing scope, quota) log a warning and never fail the run. Results are recorded in
`youtube_result.json` (`caption_id`, `playlist_items`); a rerun only does the missing parts and
never re-uploads the video. `--dry-run` lists the captions file and target playlists.

Quota per episode (10,000 units/day): about 1+1 inserts (video and Short), 50 for the thumbnail,
400 for the captions and about 50 per playlist write.

## One-time re-auth for the `youtube.force-ssl` scope

Captions and playlist writes need `https://www.googleapis.com/auth/youtube.force-ssl`; tokens
issued earlier only carry `youtube.upload`, so those steps warn until you re-authorize:

1. Add the `youtube.force-ssl` scope to the OAuth consent screen (keep it "In production").
2. Run `uv run --native-tls newsroom-youtube auth --client-secrets ~/client_secret.json`, approve,
   and copy the printed refresh token.
3. AWS console (us-east-1) -> Systems Manager -> Parameter Store -> `/newsroom/youtube/refresh_token`
   -> Edit, paste the new value, Save changes (CloudShell works as well).
