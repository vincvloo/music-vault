# Metrics, dashboard, curation & launcher

## Counting rules

- A **play** is any row in `plays`. Stats default to **counted plays**: `is_complete = 1`, or `is_complete IS NULL` (YouTube, where duration is unknown).
- **Listening time** only sums plays where `ms_played` is known. YouTube is shown as a play count only, labelled as such.
- Hours and days use the `display_timezone` setting (local time), but data is stored in UTC.

## Global controls

- **Scope**: All history / All Love only (only tracks in `track_love` with `is_loved = 1`).
- **Timeframe**: Month / Year / All time, plus a custom range.
- **Platform filter**: Spotify / YouTube / YouTube Music.

## Panels

| Panel | Content |
|---|---|
| Overview | Plays, hours, unique tracks and artists; month-over-month bars |
| Styles over time | Stacked area of `primary_style` per month |
| Where I listen | Platform split; device split (Spotify extended data only) |
| Recurrence vs. Love | Scatter: x = plays (log scale), y = love + memory count. Quadrants: **Loved Staples**, **Passive Utility**, **Quiet Anchors**, **Transitory** |
| Daypart heatmap | 7 × 24 grid of plays |
| Sync status | Last sync per source, pause toggle, Refresh button, gap/staleness warnings |

## Derived metrics

Implemented as SQL views (or Python where SQL gets awkward), recomputed on demand. Fine for a personal dataset.

| Metric | Definition |
|---|---|
| Sessions | Consecutive plays with gap < 20 min |
| Comeback tracks | 0 plays for ≥ 12 months, then ≥ 1 play |
| Discovery vs. loyalty | Per month: % of tracks with their first-ever play that month |
| Love-to-play ratio | % of counted plays that are of loved tracks |
| Memory coverage | % of loved tracks with ≥ 1 memory |
| Phase decay | > 10 plays in one calendar month, then 0 plays in the following 2 quarters |
| Nostalgia gap | year listened − `release_year` (only when the release year is known) |

## Love proposals

- **Rule**: a track that isn't loved and has no `stats_only` decision, with **≥ 8 counted plays across ≥ 2 distinct months**, gets a `pending` proposal. Thresholds are in `settings`.
  - The spec's `legacy_diff_years ≥ 3` rule no longer applies: every Excel row is already loved (D6).
- Runs after every sync or import.
- **Queue UI**: one card per track with its play history sparkline and reason. Choices:
  - **Accept** → added to `track_love` (`recurrence_proposed`)
  - **Snooze** → hidden for 30 days by default
  - **Keep in stats only** → never proposed again
- **Memory nudge**: when a track gets ≥ 10 plays in 7 days, show "Attach a memory?" on its card. No AI is needed for this.

## Memories (two-tap flow)

1. On any track row or card, tap ♡+.
2. Bottom sheet: choose an existing memory (search) **or** type a title and save. People, place, period and notes are optional and can be added later.

A memory page lists all its tracks and can launch them in order.

## Quick sort

One card at a time, ten in a row (`/sort`): songs to decide (→ or swipe right: Love, ← not a favourite, ↓ later, Z undo), moments, and memories without a date.

## Your playlists

Any ready-made list, era, memory or artist can be saved as a playlist, then renamed, reordered and played. A saved playlist is a copy: it doesn't change when its source does.

## Search

Ctrl+K, `/` or the magnifier: artists, songs, memories, eras and playlists. A group holding exactly what you typed comes first.

## Artist page

First play, biggest month, rank per year, top and forgotten songs, linked memories, artists on songs together.

## Versions

Same artist, same title once "live", "remix", "acoustic" and so on are set aside. **Nothing is merged**: each version keeps its own plays and love in every stat; only the Versions card adds them up. The same title by another artist is only suggested as a cover, for you to confirm.

## Your year

Images drawn on the device (1080 × 1350), to save or share. Memories are listed on the page and never drawn in the images.

## Smart launcher

Each track shows the buttons that are available:

| Target | Link |
|---|---|
| Spotify app | `spotify:track:{id}` (Android opens the Spotify app) |
| Spotify web | `https://open.spotify.com/track/{id}` |
| YouTube Music | `https://music.youtube.com/watch?v={video_id}` (Android opens YT Music via app links) |
| YouTube | `https://www.youtube.com/watch?v={video_id}` |
| Search fallback | `https://open.spotify.com/search/{q}` / `https://music.youtube.com/search?q={q}`, used when an id is missing or the link fails |

The default button is set per device (phone vs. PC) in local storage.
