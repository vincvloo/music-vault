# Music Vault

A self-hosted music intelligence engine and memory vault. It merges your listening history from Spotify and YouTube / YouTube Music into one database you own. It separates what you *play* from what you *love*, and attaches personal memories (people, places, eras, notes) to tracks.

Streaming services are only used as players: the vault is the index, and tracks open in Spotify or YouTube through deep links.

## Status

Milestones 1 (data engine) and 2 (web app) are built. Live sync (M3) and genre enrichment (M4) are next.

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

Other commands: `vault review` (resolve uncertain matches in the terminal), `uv run pytest` (tests). For frontend development, run `npm run dev` in `frontend/` alongside `vault serve`.

## Your data stays private

Everything personal lives in `data/`, which is git-ignored and never pushed:

- `data/vault.db`: the database
- `data/exports/`: drop your Takeout, Spotify exports and Excel sheet here
- `data/uploads/`: files uploaded through the web app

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
| [docs/roadmap.md](docs/roadmap.md) | Draft phases (to be refined in planning) |
| [docs/open-questions.md](docs/open-questions.md) | Things still to confirm |
