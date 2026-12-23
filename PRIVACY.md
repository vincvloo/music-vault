# Privacy policy — Music Vault

Music Vault is a personal, self-hosted app. It runs on its owner's own computer and is used only by its
owner. There is no Music Vault server, account or company.

## What the app accesses

- **Google (YouTube activity)**: with your permission (scope `dataportability.myactivity.youtube`), the
  app asks Google's Data Portability API for an export of your YouTube and YouTube Music activity, at most
  once a day, while the time-limited access you granted lasts.
- **Files you import** yourself (Google Takeout, Spotify exports, a spreadsheet).

## Where your data goes

- Everything is stored **only on your own computer**, in a local database file (`app/data/vault.db`) and an
  uploads folder (`app/data/uploads/`). The app never uploads these, and they are excluded from the public
  code repository.
- Backups are kept next to that database (`app/data/backups/`). If you choose a second backup folder, copies go
  there too, without your keys, tokens and PIN. If that folder is synced to a cloud service, that service
  receives them.
- The Google refresh token is stored in that same local database and is used only to request your own
  exports.
- No data is sold, shared, or sent to third parties. No analytics or advertising.

## Outside services the app contacts

- **Google** (sign-in and your exports), only as described above.
- **MusicBrainz** (an open music encyclopedia): artist names and song titles are sent to look up styles,
  countries and release years. No listening history or personal information is sent.
- **YouTube Data API** (optional, with your own key): public video IDs are sent to read video lengths.
- **Google Gemini** (optional, with your own key, only when you start it): artist names and song titles are
  sent to suggest styles and languages. On its free tier, Google may use them to improve its products.
- **ListenBrainz** (optional): your public listens are read from the user name you give.

## Your control

- **Disconnect** in the app's Settings removes the stored token and asks Google to revoke the access
  (`authorization:reset`). You can also remove access at <https://myaccount.google.com/permissions>.
- Deleting the `app/data/` folder deletes everything the app stored.

## Google API data

Music Vault's use of information received from Google APIs adheres to the
[Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy),
including the Limited Use requirements.

## Contact

Questions: open an issue at <https://github.com/vincvloo/music-vault/issues>.
