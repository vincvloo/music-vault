# Music Vault

[![CI](https://github.com/vincvloo/music-vault/actions/workflows/ci.yml/badge.svg)](https://github.com/vincvloo/music-vault/actions/workflows/ci.yml)

A self-hosted music intelligence engine and memory vault. It merges your listening history from Spotify and YouTube / YouTube Music into one database you own. It separates what you *play* from what you *love*, and attaches personal memories (people, places, eras, notes) to tracks.

Streaming services are only used as players: the vault is the index, and tracks open in Spotify or YouTube through deep links.

## Status

Built and in daily use:

- **History**: Google Takeout (JSON or HTML), Spotify exports (Extended Streaming History and Account data, ready for when they arrive) and the legacy Excel sheet, imported from the CLI or the web app, with several accounts.
- **Live sync** while the vault runs: YouTube and YouTube Music every day through Google's Data Portability API, Spotify every hour through ListenBrainz (works with a Free account). Plays found by both an export and a sync are counted once.
- **Enrichment**: styles, genres, countries and release years from MusicBrainz, for artists and songs; YouTube listening time estimated from video lengths; YouTube videos sorted into music and non-music with YouTube's own category.
- **Web app**: dashboard, All Love proposals, memories, review queue, launcher; usable on the PC and on a phone on the same Wi-Fi.

Next: AI styles for artists MusicBrainz doesn't know (Ollama, local), monthly era summaries.

## Quick start

Requirements: Python with [uv](https://docs.astral.sh/uv/), Node.js.

```powershell
cd backend
uv sync
uv run vault init
uv run vault set-pin
uv run vault timezone Europe/Paris      # your own IANA timezone
uv run vault import ..\data\exports      # a file, a folder or a .zip
uv run vault stats
```

Build the web app once (and after frontend changes), then start it:

```powershell
cd frontend
npm install
npm run build
cd ..\backend
uv run vault serve
```

Open `http://localhost:8765` on the PC (no PIN needed there: the PIN only protects access from other devices). On your phone, use the `http://<pc-ip>:8765` address that `vault serve` prints (same Wi-Fi). The first time, Windows may ask to allow Python through the firewall on **private** networks.

Every push runs the checks on GitHub (`.github/workflows/ci.yml`): backend lint and tests on Linux and Windows, frontend lint, type check and build. Run the same locally with `uv run ruff check src tests`, `uv run pytest` and `npm run lint && npm run build`.

Other commands: `vault review` (resolve uncertain matches in the terminal), `vault enrich` (MusicBrainz styles and countries), `vault durations` (YouTube video lengths and categories, needs your free YouTube Data API key), `uv run pytest` (tests). For frontend development, run `npm run dev` in `frontend/` alongside `vault serve`.

## Live sync (one-time setup in Settings)

| Card | What you set up | Then |
|---|---|---|
| YouTube sync (Google) | Your own Google Cloud OAuth client (Desktop app JSON), then **Connect Google** on the PC. Steps are in the card. | One export a day. While the Google app is in *Testing*, access lasts 7 days: the dashboard reminds you to reconnect. Needs an EU/EEA Google account. |
| Spotify sync (ListenBrainz) | A free ListenBrainz account with Spotify connected (*Settings → Music services*), and your user name in the card. | Checked every hour; plays made while the PC was off are caught up. Your listens are public on ListenBrainz. |
| YouTube listening time | A free YouTube Data API key | Video lengths (listening time) and categories (sorting music from the rest). |

Syncs run only while `vault serve` is running.

## Your data stays private

Everything personal lives in `data/`, which is git-ignored and never pushed:

- `data/vault.db`: the database
- `data/backups/`: daily compressed backups, also made before each database upgrade. Restore one in *Settings → Backups* or with `vault restore`. Set a second folder there (another drive) to survive a disk failure
- `data/exports/`: drop your Takeout, Spotify exports and Excel sheet here
- `data/uploads/`: files uploaded through the web app, and the daily Google exports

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
| [docs/vision.md](docs/vision.md) | Goals, principles, what v1 includes and excludes |
| [docs/decisions.md](docs/decisions.md) | Every decision taken so far, and why |
| [docs/data-sources-and-sync.md](docs/data-sources-and-sync.md) | Exports, ListenBrainz, Google Data Portability API, polling, gap detection |
| [docs/schema.md](docs/schema.md) | SQLite schema |
| [docs/ingestion-and-matching.md](docs/ingestion-and-matching.md) | Parsers, normalization, deduplication, legacy Excel import |
| [docs/metrics-and-dashboard.md](docs/metrics-and-dashboard.md) | Dashboard panels, derived metrics, love proposals, launcher |
| [docs/ai-and-enrichment.md](docs/ai-and-enrichment.md) | Genre enrichment and local-first AI |
| [docs/roadmap.md](docs/roadmap.md) | Phases, what's done and what's next |
| [docs/open-questions.md](docs/open-questions.md) | Things still to confirm |
