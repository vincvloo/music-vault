# Decision log

Decisions taken during the scoping Q&A (2026-12-18). Add new entries at the bottom; don't rewrite old ones, supersede them.

| # | Topic | Decision | Why |
|---|---|---|---|
| D1 | Initial data | Spotify Extended Streaming History, YouTube Takeout, legacy Excel sheet | These are the exports available now |
| D2 | Deployment | Backend on the Windows PC; PWA used from the PC and an Android phone on home Wi-Fi | Free, private, and works on mobile at home |
| D3 | Stack | Python for ingestion, sync, metrics and API; TypeScript for the web UI; SQLite in WAL mode | Python is best for parsing and fuzzy matching; TypeScript is best for UI |
| D4 | Docs | Markdown in `docs/`, versioned with the code | |
| D5 | v1 scope | Dashboard, All Love curation, Memories and Smart launcher are all in v1 | User priority |
| D6 | Excel → Love | **Every** Excel row is imported as loved (`source_of_love = excel_import`); appearance count and Diff Years are kept | The sheet is already a curated list |
| D7 | Genres | Free sources first (MusicBrainz tags/genres), AI fills gaps, a manual value always wins | Low cost; the user stays in control |
| D8 | AI | Local first (Ollama); Gemini free tier or NVIDIA can be plugged in as optional providers. Only track, artist and genre data may go to cloud providers, **never memories** | Free and private; free cloud tiers may use prompts for training |
| D9 | Spotify capture | Spotify account is **Free**, so the Spotify Web API (which needs Premium since Feb 2026) is not used. **ListenBrainz** (connected to Spotify) is polled when set up; otherwise Spotify "Account data" re-exports, with reminders when data is stale | No Premium, no Last.fm |
| D10 | Last.fm | Not used | User preference |
| D11 | YouTube capture | Google **Data Portability API** (official; user is in the EU/EEA), `myactivity.youtube` scope with time-based access, synced daily. Google Takeout is the fallback. ytmusicapi is **not** used | Official API with exact timestamps; covers YouTube and YouTube Music |
| D12 | Polling | Every **1 hour** while the backend runs, with a **pause** toggle and a **Refresh** button. Each source respects its own limits (YouTube once per 24 h) | User preference |
| D13 | Gap detection | When a sync's data doesn't overlap the last stored play, flag a gap and suggest a full re-export | Never lose history silently |
| D14 | Data protection | One SQLite DB, no special encryption. Memories live in their own table, linked to tracks many-to-many | Personal project; keep it simple |
| D15 | Styles & genres | Several styles per artist and per song, grouped into 17 genres + Other; a song inherits its artist's styles unless it has its own; you can regroup styles | One label per track was too coarse; genres keep charts readable |
| D16 | Accounts | Every play carries the account it came from (e.g. two Google accounts); the dashboard filters by account; renaming merges | Several exports from different accounts |
| D17 | YouTube sorting | YouTube's own video category sorts Review (Music imported, clear non-music set aside); your channel choices always win; videos without a channel are never auto-imported | Thousands of videos were waiting in Review |
| D18 | ListenBrainz | Read the public listens with the user name only (no token stored); keep Spotify listens only; pair them with export plays up to one song apart | ListenBrainz may date plays at their start or end |
| D19 | Featured artists | A track has one main artist plus featured artists (`track_artists`). `feat.`/`ft.`/`(with …)` and collaborations written as `A x B`, `A & B`, `A, B` are split, unless the whole name is a band (MusicBrainz, or the artist of 3+ tracks); a collaboration track merges into the same song by its main artist. In stats every artist of a track gets the play, and spellings are grouped (OrelSan = Orelsan) | Collaborations were split into separate songs under made-up artists |
