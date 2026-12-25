# Roadmap

| Phase | Goal | Done when | Status |
|---|---|---|---|
| 0. Foundations | Repo layout, Python project, SQLite + migrations, settings | `vault init` creates the DB | ✅ |
| 1. Backfill | Parsers for Spotify Extended, Takeout, Excel; normalization, matching, dedupe, review queue (CLI) | Your real exports are imported, with duplicates and review items under control | ✅ YouTube, Excel and Spotify (last 12 months) |
| 2. Metrics | SQL views for all derived metrics, love proposal rule | Metrics can be queried from the CLI | ✅ |
| 3. Web app v1 | FastAPI API + TypeScript PWA: dashboard, love queue, memories, launcher, review screen | Usable on PC and Android over Wi-Fi | ✅ (still to try on a real phone) |
| 4. Live sync | ListenBrainz poller, Data Portability daily sync, Account data import, scheduler, pause/refresh, gap detection | New plays appear without manual exports | ✅ Google daily, ListenBrainz hourly |
| 5. Enrichment | Styles, genres, countries, release years (MusicBrainz); styles and languages (Gemini) | Styles chart is filled in | ✅ The lookups carry on by themselves |
| 6. Playlists | Similar, old love, to rediscover, by type, by language | Playable in YouTube | ✅ |
| 7. Real app | `app/` and `dev/` folders, Windows app with its own window and icon, start with Windows, daily backups, phone setup | Nothing to do by hand day to day | ✅ |
| 8. Eras | Eras cut where your taste shifts, and questions that turn moments into memories, without AI | Your history reads as chapters with your memories | ✅ |
| 9. Looking back | On this day, people and places, time capsules, monthly letter, without AI | Your memories and your listening tell one story | ✅ |
| 10. Everyday use | Quick sort, saved playlists, search, artist pages, versions, year in images | Sorting is quick, and anything is a few keys away | ✅ |
| Later | Spotify API poll if you get Premium | — | |

Spotify **Extended Streaming History**: not received yet; the Account data export (last 12 months) is imported. Import the full history from the web app when it arrives; plays already synced through ListenBrainz are not counted twice.
