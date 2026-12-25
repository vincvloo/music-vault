# Music Vault

[![CI](https://github.com/vincvloo/music-vault/actions/workflows/ci.yml/badge.svg)](https://github.com/vincvloo/music-vault/actions/workflows/ci.yml)

A self-hosted music intelligence engine and memory vault. It merges your listening history from Spotify and YouTube / YouTube Music into one database you own. It separates what you *play* from what you *love*, and attaches personal memories (people, places, eras, notes) to tracks.

Streaming services are only used as players: the vault is the index, and tracks open in Spotify or YouTube through deep links.

## Status

Built and in daily use:

- **History**: Google Takeout (JSON or HTML), Spotify exports (Extended Streaming History and Account data, ready for when they arrive) and the legacy Excel sheet, imported from the CLI or the web app, with several accounts.
- **Live sync** while the vault runs: YouTube and YouTube Music every day through Google's Data Portability API, Spotify every hour through ListenBrainz (works with a Free account). Plays found by both an export and a sync are counted once.
- **Enrichment**: styles, genres, countries and release years from MusicBrainz, for artists and songs; YouTube listening time estimated from video lengths; YouTube videos sorted into music and non-music with YouTube's own category.
- **Web app**: dashboard, All Love proposals with a quick sort, memories, eras, saved playlists, search, artist pages, song versions, a year in images, review queue, launcher; usable on the PC and on a phone on the same Wi-Fi.

Next: see the [roadmap](dev/docs/roadmap.md).

## Two folders

| Folder | What it is | Address |
|---|---|---|
| `app/` | The vault you use every day, with your real data in `app/data/`. Never pushed to GitHub. | `http://localhost:8765` |
| `dev/` | The code, and a practice copy of the data in `dev/data/` (also never pushed). Shows a DEV badge. | `http://localhost:8766` |

They don't affect each other: nothing you change in `dev/` reaches the app until you press **Update** in the app (Settings → This app) or run `dev\update-app.cmd`.

| Double-click | What it does |
|---|---|
| **Music Vault** in the Start menu, or `app\Music Vault` | Opens the vault. Closing its window leaves it running (syncs, lookups, backups); **Quit** on its icon near the clock stops it. *Settings → This app* makes it start with Windows. |
| `dev\start-dev.cmd` | Builds and starts the dev version on this PC only, without syncs or automatic backups |
| `dev\update-app.cmd` | Tests the code, then installs it in `app/` (creates it the first time). Your data stays; quit the vault first. |
| `dev\refresh-dev-data.cmd` | Replaces the dev data with a fresh copy of the app's, without keys and tokens |

## Quick start

Requirements: Windows, [uv](https://docs.astral.sh/uv/), Node.js. Run `dev\update-app.cmd`, then open **Music Vault** from the Start menu.

`app\vault.cmd` runs any command on the real vault, from a terminal:

```powershell
app\vault.cmd timezone Europe/Paris        # your own IANA timezone
app\vault.cmd import app\data\exports      # a file, a folder or a .zip
app\vault.cmd stats
```

## On your phone

*Settings → Phone*, on the PC: scan the QR code with your phone. There is nothing to choose or type: the code adds that device. It works on the same Wi-Fi; the first time, Windows may ask to allow Python through the firewall on **private** networks.

Away from home, use [Tailscale](https://tailscale.com), a private network between your own devices: `tailscale serve --bg 8765` gives the vault an HTTPS address that only they can open. Android needs that address to install the vault as an app (Chrome: ⋮ → Install app).

Every push runs the checks on GitHub (`.github/workflows/ci.yml`): backend lint and tests on Linux and Windows, frontend lint, type check and build. Run the same locally, in `dev/backend` and `dev/frontend`, with `uv run ruff check src tests`, `uv run pytest` and `npm run lint && npm run build`.

Other commands: `vault review` (resolve uncertain matches in the terminal), `vault enrich` (MusicBrainz styles and countries), `vault durations` (YouTube video lengths and categories, needs your free YouTube Data API key), `uv run pytest` (tests). For frontend development, run `npm run dev` in `dev/frontend/` alongside `start-dev.cmd`.

## Live sync (one-time setup in Settings)

| Card | What you set up | Then |
|---|---|---|
| YouTube sync (Google) | Your own Google Cloud OAuth client (Desktop app JSON), then **Connect Google** on the PC. Steps are in the card. | One export a day. While the Google app is in *Testing*, access lasts 7 days: the dashboard reminds you to reconnect. Needs an EU/EEA Google account. |
| Spotify sync (ListenBrainz) | A free ListenBrainz account with Spotify connected (*Settings → Music services*), and your user name in the card. | Checked every hour; plays made while the PC was off are caught up. Your listens are public on ListenBrainz. |
| YouTube listening time | A free YouTube Data API key | Video lengths (listening time) and categories (sorting music from the rest). |

Syncs run only while the vault is running.

## Your data stays private

Everything personal lives in `app/data/` (and its practice copy `dev/data/`), which is git-ignored and never pushed:

- `app/data/vault.db`: the database
- `app/data/backups/`: daily compressed backups, also made before each database upgrade. Restore one in *Settings → Backups* or with `vault restore`. Set a second folder there (another drive) to survive a disk failure
- `app/data/exports/`: drop your Takeout, Spotify exports and Excel sheet here
- `app/data/uploads/`: files uploaded through the web app, and the daily Google exports

API keys, the Google client and its tokens are stored only in that database (or environment variables) and are never shown again by the app. Only artist names and song titles are sent to MusicBrainz; memories never leave the PC. See [PRIVACY.md](PRIVACY.md).

## How it runs (v1)

- A Python backend on your Windows PC owns one SQLite database. It handles ingestion, sync, metrics and the API.
- A TypeScript web app (PWA) is served by that backend and opened from:
  - the PC itself (`http://localhost:<port>`)
  - your Android phone on the same Wi-Fi (`http://<pc-ip>:<port>`)
- Nothing is hosted in the cloud.

## Documentation

| Doc | What it covers |
|---|---|
| [dev/docs/vision.md](dev/docs/vision.md) | Goals, principles, what v1 includes and excludes |
| [dev/docs/decisions.md](dev/docs/decisions.md) | Every decision taken so far, and why |
| [dev/docs/data-sources-and-sync.md](dev/docs/data-sources-and-sync.md) | Exports, ListenBrainz, Google Data Portability API, polling, gap detection |
| [dev/docs/schema.md](dev/docs/schema.md) | SQLite schema |
| [dev/docs/ingestion-and-matching.md](dev/docs/ingestion-and-matching.md) | Parsers, normalization, deduplication, legacy Excel import |
| [dev/docs/metrics-and-dashboard.md](dev/docs/metrics-and-dashboard.md) | Dashboard panels, derived metrics, love proposals, launcher |
| [dev/docs/ai-and-enrichment.md](dev/docs/ai-and-enrichment.md) | Styles from MusicBrainz, and AI suggestions |
| [dev/docs/roadmap.md](dev/docs/roadmap.md) | Phases, what's done and what's next |
| [dev/docs/open-questions.md](dev/docs/open-questions.md) | Things still to confirm |
