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

Google Gemini (free tier, your own key) is the only AI used, and only when you start it:

| Task | What Gemini receives | Result |
|---|---|---|
| Styles for artists MusicBrainz can't place | Artist name, up to 3 song titles | Suggestions you accept, change or reject |
| Language of a song | Artist and title | A language tag, marked "ai" |

Free-tier prompts may be used by Google to improve its products. Once started, both jobs carry on by themselves until done (`vault/jobs.py`).

### Privacy rule

Gemini only receives **track titles and artist names**. Memory titles, people, places and notes are **never** sent off the PC: features that use memories are built from rules, without AI.
