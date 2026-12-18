# Open questions

To settle during planning or once sample files are available.

## Data

1. **Excel columns.** What exactly do "Number of appearances" and "Diff Years" mean (appearances in what? last year − first year?), and which separator does the Song/artist column use? A copy of the sheet in the project folder would settle it.
2. **Samples.** Put your exports in `data/exports/` (git-ignored) so the parsers are built against real data.
3. **Variants.** Should live, remix and acoustic versions be separate tracks (current default) or merged with the original for stats?
4. **YouTube non-music.** Default to ignoring unclassified videos, or always ask?

## Sync

5. **ListenBrainz + Spotify Free.** Does ListenBrainz's Spotify connection record plays for a Free account? Test it during setup. If not, Spotify stays export-only.
6. **Data Portability setup.** Confirm that a personal Google Cloud project in *testing* mode (you as the only test user) can get time-based access for `myactivity.youtube` without Google's app verification.
7. ~~Backend always on?~~ **Decided:** manual launch in v1.

## App

8. ~~LAN security~~ **Decided:** simple PIN (`vault set-pin`) for other devices on the Wi-Fi, remembered per device. The PC itself needs no PIN.
9. ~~Frontend framework~~ **Decided:** React + Vite, in TypeScript.
10. **Primary style list.** Which ~10–15 high-level genres?
11. **Display timezone.** Which timezone to use (your home IANA zone), and should travel periods use the export's `conn_country`?
