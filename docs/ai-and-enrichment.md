# Genre enrichment & AI

## Genres (D7)

Priority order. A higher level is never overwritten by a lower one:

1. **Manual**: whatever you set in the UI.
2. **MusicBrainz**: artist/recording genres and tags. Free, no key, max **1 request/second**, and a descriptive `User-Agent` is required. Results are cached in `artist_tags`.
3. **AI fill-in**: only for artists with no usable tags.
4. Otherwise `unclassified`.

Notes:

- The Spotify artist-genre endpoint needs a Premium-owned app, so it's not used.
- `primary_style` comes from a small fixed list of high-level genres (to be defined) so the "Styles over time" chart stays readable. Detailed tags go to `secondary_styles_json`.

## AI (D8)

A small provider interface: `complete(prompt, json_schema) -> json`. Providers:

| Provider | Role | Notes |
|---|---|---|
| **Ollama** (local) | Default | Free, private; a small instruction model is enough for labels |
| Google Gemini API (free tier) | Optional | Free-tier prompts may be used by Google to improve products |
| NVIDIA build.nvidia.com | Optional | Free trial credits on hosted open models |

Gemini and NVIDIA both expose OpenAI-compatible endpoints, so one client covers all three providers.

### Privacy rule

Cloud providers only receive **track titles, artist names, genres and aggregate counts**. Memory titles, people, places and notes are **never** sent off the PC. Tasks that need memory content run on Ollama only, or not at all.

### AI tasks

| Task | Input | Output | When |
|---|---|---|---|
| Genre fill-in | Artist name (+ a few track titles) | Primary style from the fixed list, plus secondary tags | Batch, after import |
| Era summary | Top artists/styles/sessions of a month | Short label, e.g. "Oct 2023 — Minimal ambient & late-night synth" | Monthly, on demand |

All AI output is labelled as such and can be edited.
