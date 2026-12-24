# Open questions

To settle during planning or once sample files are available.

## Data

1. **Excel columns.** What exactly do "Number of appearances" and "Diff Years" mean (appearances in what? last year − first year?), and which separator does the Song/artist column use? A copy of the sheet in the project folder would settle it.
2. **Samples.** Put your exports in `app/data/exports/` (git-ignored) so the parsers are built against real data.
3. **Variants.** Should live, remix and acoustic versions be separate tracks (current default) or merged with the original for stats?
4. ~~YouTube non-music~~ **Decided:** sorted with YouTube's category (Music imported, clearly non-music set aside); the rest waits in Review. Your channel choices are remembered.

## Sync

5. ~~ListenBrainz + Spotify Free~~ **Confirmed:** it records plays for a Free account (from the day it's linked).
6. ~~Data Portability setup~~ **Confirmed:** works in *Testing* mode without verification, with access limited to 7 days at a time (reconnect from Settings).
7. ~~Backend always on?~~ **Decided:** a Windows app that can start with Windows.

## App

8. ~~LAN security~~ **Decided:** no PIN. A phone or tablet is added by scanning the QR code in Settings → Phone, and remembered. The PC itself is always in.
9. ~~Frontend framework~~ **Decided:** React + Vite, in TypeScript.
10. ~~Primary style list~~ **Decided:** 17 genres plus Other (see [ai-and-enrichment.md](ai-and-enrichment.md)); you can regroup styles.
11. **Display timezone.** Which timezone to use (your home IANA zone), and should travel periods use the export's `conn_country`?
