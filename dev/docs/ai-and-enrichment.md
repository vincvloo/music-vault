# Genre enrichment & AI

## Genres (D7)

Priority order. A higher level is never overwritten by a lower one:

1. **Manual**: whatever you set in the UI.
2. **MusicBrainz**: artist/recording genres and tags. Free, no key, max **1 request/second**, and a descriptive `User-Agent` is required. Results are cached in `artist_tags`.
3. **AI fill-in**: only for artists with no usable tags.
4. Otherwise `unclassified`.

Notes:

- The Spotify artist-genre endpoint needs a Premium-owned app, so it's not used.
- Artists and songs have **several styles** (precise labels such as "Hard rock"). A song uses its artist's styles unless it has its own. Sources, first one available wins: your own > Excel sheet > MusicBrainz > AI.
- Styles are grouped into **genres** so the "Genres over time" chart stays readable: Metal, Punk, Hip-hop, Soundtrack, Chanson, Classical, Jazz, R&B / Soul, Reggae, Latin, Country, Blues, Folk, Electronic, Rock, Pop, World, Other. Automatic rules decide the genre of a style; the Genres & styles page moves a style to another genre or a new one. Code: `vault/styles.py`.
- MusicBrainz lookup (`vault/enrich.py`, Settings → Styles & countries, or `vault enrich`): artists first, most played and loved first, for styles and country; then loved or often played songs, to fill missing **release years** and propose a song's own styles when they bring a genre its artist doesn't have (you accept or keep the artist's). MusicBrainz is often busy: the lookup follows its `Retry-After` answers, so a full pass takes about a day in the background.
- Only artist names and song titles are sent to MusicBrainz.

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
