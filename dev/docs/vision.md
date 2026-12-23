# Vision

## Problem

Streaming platforms are built for engagement, not for keeping your history or recording what music means to you. History is split across Spotify and YouTube, play counts mix real affection with background noise (study loops, gym playlists), and there is nowhere to record *why* a song matters.

## Core ideas

1. **One repository you own.** Every play from Spotify, YouTube and YouTube Music is normalized into one local SQLite database. If you stop using a platform, nothing is lost.
2. **Signal vs. noise (the All Love vault).** The `plays` log records everything. The `track_love` table only holds tracks *you* decided you love. Repetition can *propose* a track for the vault (Accept / Snooze / Keep in stats only), but it never adds one automatically.
3. **Memories.** A memory (title, people, place, period, notes) can be linked to many tracks, and a track can have many memories.
4. **The vault is the brain, platforms are just players.** Every track keeps a Spotify URI, a YouTube URL and a search fallback, so it can always be opened somewhere.
5. **Data evolves.** Start from history exports (Spotify GDPR, Google Takeout, legacy Excel). Then keep it current with ListenBrainz and Google's official Data Portability API, falling back to periodic re-exports.

## Principles

- **Local first.** The database stays on your PC. There is no cloud hosting in v1.
- **Official or open sources.** Use official APIs or open services (ListenBrainz, MusicBrainz). No Last.fm, no cookie-scraping libraries.
- **Never invent data.** Legacy Excel counts become attributes, never fake plays. Uncertain matches go to a review queue instead of being guessed.
- **Re-imports are safe.** Importing the same export twice never creates duplicates.
- **Memories stay private.** Memory content (people, notes) is never sent to a cloud AI provider.
- **Low-friction input.** Adding a memory takes two taps from a track.

## Scope of v1

In scope (all four are equally important):

- Stats dashboard
- All Love curation (proposal queue + vault)
- Memories
- Smart launcher (Spotify / YouTube deep links)

Out of scope for v1:

- Cloud hosting / Postgres
- Multi-user
- Audio fingerprinting or a Rust capture daemon
- Third-party scrobbler apps (Pano Scrobbler, Web Scrobbler)
