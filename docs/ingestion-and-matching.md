# Ingestion & matching

## Pipeline

```
file / API ─▶ parser ─▶ staging_raw ─▶ music filter ─▶ normalize ─▶ match track ─▶ dedupe ─▶ plays
                                                                       │
                                                         ambiguous ─▶ review queue
```

1. **Parse** each source into a common record: `{artist, title, album?, spotify_uri?, youtube_video_id?, played_at_utc (start), precision, ms_played?, platform, source_type, extras}`.
2. **Stage**: insert into `staging_raw` keyed by `source_event_key` (skip if already present). This is what makes re-imports safe.
3. **Music filter** (YouTube only): see [data-sources-and-sync.md](data-sources-and-sync.md#music-vs-non-music-on-youtube).
4. **Normalize** artist and title.
5. **Match** to an existing track or create one.
6. **Dedupe** against existing plays, then insert into `plays`.

Imports are run from the CLI (`vault import <path>`) or by uploading in the web UI. Large Spotify files are streamed rather than loaded into memory all at once.

## Normalization

Applied to both artist and title before building keys:

- Unicode NFKC, lowercase, trim, collapse whitespace; remove accents for the key only (keep them for display).
- Remove noise tokens in `()` / `[]`, e.g.:
  - `official video`, `official audio`, `official music video`, `lyrics`, `lyric video`, `4k`, `hd`, `visualizer`, `audio`
  - `remastered`, `remaster 2011`, `- remastered 2009`
- Keep meaningful version tokens as a *variant* flag rather than deleting them: `live`, `acoustic`, `remix`, `edit`, `instrumental`. Variants are matched to separate tracks by default (open question: merge into one?).
- YouTube titles: split `Artist - Title` (also `–`, `—`, `|`); when there's no separator, use the channel name (minus ` - Topic` / `VEVO`) as the artist.
- Featured artists (`feat.`, `ft.`, `featuring`) are dropped from the key, and kept in `track_artists` (`credits.py`).
- Collaborations in the artist name (`BABYMETAL x @ElectricCallboy`, `Lomepal & Orelsan`, `Post Malone, Swae Lee`) are split after each import: the first artist becomes the main one, the others are featured, and the track merges into the same song if it exists. `&`, `,` and `with` are **not** split when the whole name is a band: MusicBrainz knows it, or it's the artist of 3+ tracks (Bigflo & Oli, Simon & Garfunkel). `vault credits` reruns this on the whole vault.
- A bracketed or dash segment is only removed when *every* word in it is noise (so "(Taylor's Version)" stays).
- `canonical_key = slug(artist) + "::" + slug(title)`.

## Matching order

1. **Exact id**: `spotify_uri`, `youtube_video_id` or a `track_aliases` hit → match (confidence 1.0).
2. **Canonical key** equal → match (0.95).
3. **Fuzzy**: rapidfuzz `token_sort_ratio` on title among tracks of the same artist slug and same variant (or fuzzy artist ≥ 90). `token_set_ratio` was rejected because it scores "Love" vs. "Love Story" at 100:
   - ≥ 92 → auto-match
   - 80–92 → new track **and** `ambiguous_review` with the close candidate. The play is counted right away; choosing "Same track" in review merges the two tracks (plays, aliases, love, memories).
   - < 80 → new track
4. **Optional MusicBrainz lookup** (later): resolve to a recording MBID/ISRC to merge tracks across platforms.
5. Every decision is written to `track_aliases`, so the next import of the same variant is instant.

The review queue in the UI shows the candidates side by side: *Same track / Different track / Ignore*.

## Cross-source deduplication

The same play can arrive twice, e.g. from ListenBrainz and later from an Account data export. Before inserting:

- Look for an existing play of the **same track_id and platform** whose `played_at_utc` is within:
  - **±90 s**, when both timestamps have second precision
  - **±2 min**, when one has minute precision (Account data)
- If found, keep the richer record: Extended History > Account data > ListenBrainz. Missing fields (ms_played, skipped, device) are filled in, never removed.
- Different platforms (Spotify vs. YouTube) are never merged; they're separate plays.

## Legacy Excel

Decision D6: **every row is loved**.

- **Song/artist** column: split on ` - `, ` – `, ` — `, ` / `, ` by ` (for "by", the title comes first). Normalize as above.
  - No separator, or a split that fails → `staging_raw` with `ambiguous_review`, and you fix it in the review screen.
  - Matching follows the same order as above, against tracks already imported from Spotify/YouTube. **Recommended import order: Spotify → YouTube → Excel**, so Excel rows find their existing tracks.
  - Rows with no match create a track with no plays. It's still loved, and the launcher uses its search fallback.
- **Number of appearances** column → `track_love.legacy_appearance_count`.
- **Diff Years** column → `track_love.legacy_diff_years`.
- Every resolved row → `track_love` with `source_of_love = excel_import`.
- **No `plays` rows** are created from Excel.

The exact column meanings still need confirming; see [open-questions.md](open-questions.md).
