# Roadmap (draft)

High-level phases only. The detailed plan (tasks, order, estimates) comes in the planning step.

| Phase | Goal | Done when |
|---|---|---|
| 0. Foundations | Repo layout, Python project, SQLite + migrations, settings | `vault init` creates the DB |
| 1. Backfill | Parsers for Spotify Extended, Takeout, Excel; normalization, matching, dedupe, review queue (CLI) | Your real exports are imported, with duplicates and review items under control |
| 2. Metrics | SQL views for all derived metrics, love proposal rule | Metrics can be queried from the CLI |
| 3. Web app v1 | FastAPI API + TypeScript PWA: dashboard, love queue, memories, launcher, review screen | Usable on PC and Android over Wi-Fi |
| 4. Live sync | ListenBrainz poller, Data Portability daily sync, Account data import, scheduler, pause/refresh, gap detection | New plays appear without manual exports |
| 5. Enrichment | MusicBrainz genres, Ollama provider, era summaries | Styles chart is filled in |
| Later | Spotify API poll if you get Premium, Postgres/hosting, scrobbler apps | — |

Request the Spotify **Extended Streaming History** now: it can take up to 30 days to arrive.
