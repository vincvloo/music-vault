# Roadmap

| Phase | Goal | Done when | Status |
|---|---|---|---|
| 0. Foundations | Repo layout, Python project, SQLite + migrations, settings | `vault init` creates the DB | ✅ |
| 1. Backfill | Parsers for Spotify Extended, Takeout, Excel; normalization, matching, dedupe, review queue (CLI) | Your real exports are imported, with duplicates and review items under control | ✅ YouTube and Excel; Spotify parser ready, waiting for the export |
| 2. Metrics | SQL views for all derived metrics, love proposal rule | Metrics can be queried from the CLI | ✅ |
| 3. Web app v1 | FastAPI API + TypeScript PWA: dashboard, love queue, memories, launcher, review screen | Usable on PC and Android over Wi-Fi | ✅ (phone end-to-end check still to do) |
| 4. Live sync | ListenBrainz poller, Data Portability daily sync, Account data import, scheduler, pause/refresh, gap detection | New plays appear without manual exports | ✅ Google daily, ListenBrainz hourly |
| 5. Enrichment | MusicBrainz genres, Ollama provider, era summaries | Styles chart is filled in | 🟡 MusicBrainz styles, genres, countries and release years done; Ollama and era summaries to do |
| Later | Spotify API poll if you get Premium, Postgres/hosting, scrobbler apps, start with Windows | — | |

Spotify **Extended Streaming History**: requested, not received yet (it can take up to 30 days). Import it from the web app when it arrives; plays already synced through ListenBrainz are not counted twice.
