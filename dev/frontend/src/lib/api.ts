// Thin typed client for the FastAPI backend.

export type Track = {
  track_id: string
  artist: string
  title: string
  album?: string | null
  release_year?: number | null
  spotify_uri: string | null
  youtube_video_id: string | null
  search_fallback: string
  primary_style?: string | null
  style_source?: string
  country?: string | null
  loved: number
  plays?: number
  last_played?: string | null
  memories?: number
  featured_json?: string | null   // JSON list of featured artists
}

export type MemoryKind = 'place' | 'person' | 'event' | 'period' | 'other'
export type MemoryRef = { memory_id: string; title: string; kind?: MemoryKind }

export type Memory = {
  memory_id: string
  title: string
  kind: MemoryKind
  tracks_total?: number
  parents?: MemoryRef[]
  people: string[]
  place: string | null
  period_label: string | null
  memory_date: string | null
  month: string | null
  notes: string
  created_at_utc: string
  updated_at_utc: string
  tracks?: Track[] | number
}

export type MemoryDetail = Memory & {
  tracks: Track[]
  inherited_tracks: (Track & { via: string })[]
  parents: MemoryRef[]
  children: (MemoryRef & { tracks_total: number })[]
  related: (MemoryRef & { shared: number })[]
}

export type MemorySuggestion = {
  child_id: string; child: string; parent_id: string; parent: string
  shared: number; child_songs: number; parent_songs: number
}

export type StyleList = {
  genres: string[]
  tracks_by_genre: Record<string, number>
  styles: { style: string; genre: string; auto_genre: string; moved: boolean; tracks: number }[]
  countries: { country: string; tracks: number }[]
}

export type EnrichStatus = {
  keeps_going: boolean
  job: { running: boolean; total: number; done: number; found: number; not_found: number; ambiguous: number;
         errors: number; busy: number; phase: 'artists' | 'songs'; songs_total: number; songs_done: number;
         songs_found: number; suggested: number; years: number; current: string | null; eta_minutes: number | null; last_error: string | null }
  artists_left: number
  artists: Record<string, number>
  songs_left: number
  songs: Record<string, number>
  suggestions_pending: number
  tracks_by_source: Record<string, number>
}

export type ListenBrainzStatus = {
  user: string | null; paused: boolean; account: string; last_success_at: string | null; next_allowed_at: string | null
  last_error: string | null; plays: number; last_play_at: string | null
  job: { running: boolean; started_at: string | null; message: string | null }
}

export type GoogleStatus = {
  client_set: boolean
  connected: boolean
  paused: boolean
  account: string
  consent_expires_at: string | null
  consent_days_left: number | null
  last_success_at: string | null
  next_allowed_at: string | null
  last_error: string | null
  export_pending: boolean
  job: { running: boolean; step: string; started_at: string | null; message: string | null }
}

export type YoutubeStatus = {
  key_set: boolean; key_from_env: boolean
  videos: number; videos_with_length: number; videos_unavailable: number; videos_to_fetch: number
  plays_estimated: number; hours_estimated: number
}

export type TrackDetail = Track & {
  love: { source_of_love: string; loved_at_utc: string; legacy_appearance_count: number | null; legacy_diff_years: number | null; is_loved: number } | null
  proposal: { status: string; reason: string } | null
  plays: { n: number; first: string | null; last: string | null }
  by_month: { month: string; plays: number }[]
  by_platform: { platform: string; plays: number }[]
  memories: Memory[]
  tags: Partial<Record<TagKind, string[]>>
  styles: StyleTag[]
  genres: string[]
  own_styles: boolean
  style_proposal: StyleTag[] | null
  artist_styles: { styles: StyleTag[]; source: string; automatic: StyleTag[]; automatic_source: string }
}

export type StyleTag = { style: string; genre: string }

export type StyleSuggestion = Pick<Track, 'track_id' | 'artist' | 'title' | 'youtube_video_id' | 'spotify_uri' | 'search_fallback' | 'loved'> & {
  plays: number
  styles: StyleTag[]
  artist_styles: StyleTag[]
}

export type TagKind = 'language' | 'playlist' | 'chords'
export type Tag = { kind: TagKind; value: string; tracks: number }

export type Dashboard = {
  overview: {
    plays: number
    hours: number
    hours_exact: number
    hours_estimated: number
    plays_with_duration: number
    plays_estimated: number
    unique_tracks: number
    unique_artists: number
    by_month: { month: string; plays: number; hours: number }[]
    top_tracks: (Track & { plays: number })[]
    top_artists: { artist: string; plays: number }[]
  }
  heatmap: number[][]
  where: { platforms: Record<string, number>; devices: Record<string, number> }
  styles: { month: string; styles: Record<string, number> }[]
  matrix: { track_id: string; artist: string; title: string; plays: number; loved: number; memories: number }[]
  sessions: { count: number; avg_plays: number; longest_plays: number; longest_start: string | null }
  comebacks: { track_id: string; artist: string; title: string; gap_days: number; returned_at: string }[]
  discovery: { month: string; tracks: number; new: number; new_pct: number }[]
  phase_decay: { track_id: string; artist: string; title: string; month: string; plays: number }[]
  nostalgia: { year: string; avg_gap: number; plays: number }[]
  eras: {
    plays: number; plays_known: number; coverage_pct: number
    decades: { decade: number; plays: number }[]
    by_year: { year: number; plays: number; new_pct: number; decades: Record<string, number> }[]
    top_by_decade: { decade: number; tracks: { track_id: string; artist: string; title: string; release_year: number; plays: number }[] }[]
  }
  countries: { coverage_pct: number; total: number; countries: { country: string; plays: number; artist_count: number; artists: string[] }[] }
  years: {
    year: number; plays: number; hours: number; songs: number; artists: number; new_artists: number
    top_artist: string | null; top_genre: string | null
    top_track: { track_id: string; artist: string; title: string; plays: number } | null
  }[]
  ratios: { love_to_play_pct: number; loved_tracks: number; memory_coverage_pct: number }
  variety: {
    songs: number; songs_once: number; songs_ten_plus: number; artists: number; artists_once: number
    artists_fifty_plus: number; top10_artists_pct: number; genres: number; decades: number; countries: number; memories: number
  }
  days: {
    days: number; span_days: number; longest_streak: number; longest_streak_end: string | null
    current_streak: number; hours_per_day: number
  }
}

export type PlayedTrack = Track & { plays: number }

export type Era = {
  start: string; end: string; current: boolean; title: string; auto_title: string; named: boolean
  months: number; plays: number; songs: number; new_songs: number
  genres: { genre: string; pct: number; usual_pct: number }[]
  artists: { artist: string; plays: number }[]
  tracks: (PlayedTrack & { loved: number })[]
  summary: string[]
  memories: { memory_id: string; title: string; kind: MemoryKind; month: string | null; plays: number }[]
}
export type Moment = {
  key: string; type: 'song' | 'artist' | 'day' | 'when'; month: string; plays: number; tracks: PlayedTrack[]
  artist?: string; pct?: number; date?: string; title?: string; memory_id?: string
}
type KindRef = MemoryRef & { kind: MemoryKind }
type GenrePct = { genre: string; pct: number }
export type OnThisDay = {
  date: string; today: boolean
  years: { year: number; date: string; years_ago: number; plays: number; tracks: PlayedTrack[]; first_heard: PlayedTrack[]; memories: KindRef[] }[]
  month_memories: (KindRef & { month: string })[]
}
type MemoryFacts = {
  songs: number; plays: number; peak_month: string | null; peak_plays: number
  first_played: string | null; last_played: string | null; genres: GenrePct[]; tracks: PlayedTrack[]
}
export type PersonOrPlace = KindRef & MemoryFacts & { month: string | null; with: (KindRef & { shared: number })[] }
export type MemoryStory = MemoryFacts & {
  when: string | null; dated: boolean; months: { month: string; plays: number }[]; also_then: PlayedTrack[]
}
export type Capsule = {
  capsule_id: string; title: string; opens_on: string; created_at_utc: string; opened_at_utc: string | null
  state: 'sealed' | 'ready' | 'opened'; message?: string
  snapshot?: { plays: number; genres: GenrePct[]; artists: { artist: string; plays: number }[]
    tracks: (Omit<PlayedTrack, 'track_id'> & { track_id: string | null })[] }
}
export type Letter = {
  month: string; months: string[]; paragraphs: string[]; tracks: PlayedTrack[]; discoveries: PlayedTrack[]; comebacks: PlayedTrack[]
  memories: (KindRef & { plays: number })[]
}
export type BoardData = {
  today: string
  on_repeat: PlayedTrack[]
  forgotten: { count: number; tracks: PlayedTrack[] }
  style_mix: { genre: string; pct: number }[]
  streak: { current: number; record: number }
  milestone: { artist: string; plays: number; goal: number } | null
  clock: number[]
  to_decide: number
  discovery: { year: number; new_pct: number; new_artists: number }
  era: { decade: number; pct: number }[]
  countries: { country: string; plays: number }[]
  memory: { memory_id: string; title: string; songs: number } | null
}

export type PeriodFacts = {
  plays: number; hours: number; songs: number; new_songs: number; new_songs_pct: number
  artists: number; new_artists: number
  top_artist: string; top_artist_plays: number
  top_artists: { artist: string; plays: number }[]
  top_tracks: PlayedTrack[]
  genres: { genre: string; pct: number }[]
  clock: number[]; peak_hour: number; clock_label: string
  decade: { decade: number; pct: number } | null
  top_month: string; top_month_plays: number
}

export type EvolutionYear = PeriodFacts & {
  year: number
  months: (PeriodFacts & { month: string })[]
  plays_change_pct?: number | null; hours_change_pct?: number | null
  songs_change_pct?: number | null; artists_change_pct?: number | null
}

export type PlaylistTrack = Track & { plays: number; last_played: string | null; reason: string }
export type Playlist = { kind: string; title: string; description: string; count: number; tracks: PlaylistTrack[]; youtube_ids: string[] }
export type PlaylistQuery = {
  type?: string; sub?: string; decade?: number; country?: string; language?: string
  sort?: string; track_id?: string; artist?: string; limit?: number
}
export type PlaylistOverview = {
  ready: { kind: string; title: string; description: string; count: number; preview: string[] }[]
  types: { type: string; tracks: number; plays: number; subtypes: { style: string; tracks: number }[] }[]
  decades: { decade: number; tracks: number }[]
  countries: { country: string; tracks: number }[]
  languages: { language: string; tracks: number }[]
}

export type ListSource = {
  type: 'list'; kind: string; genre?: string; sub?: string; decade?: number; country?: string; language?: string
  sort?: string; track_id?: string; artist?: string
}
export type PlaylistSource = ListSource | { type: 'era'; start: string } | { type: 'memory'; memory_id: string } | { type: 'artist'; artist: string }
export type MyPlaylist = { playlist_id: string; title: string; created_at_utc: string; updated_at_utc: string }
export type MyPlaylistCard = MyPlaylist & { count: number; has: boolean; preview: string[] }
export type MyPlaylistDetail = MyPlaylist & { tracks: PlayedTrack[] }

export type UndatedMemory = {
  memory_id: string; title: string; kind: MemoryKind; place: string | null; period_label: string | null; notes: string
  songs: number; tracks: PlayedTrack[]; guesses: { month: string; plays: number }[]
}
export type SearchResults = {
  artists: { artist: string; plays: number }[]; tracks: PlayedTrack[]
  memories: (MemoryRef & { kind: MemoryKind })[]
  eras: { start: string; end: string; title: string; current: boolean }[]
  playlists: { playlist_id: string; title: string }[]
}
export type ArtistPage = {
  artist: string; plays: number; hours: number; songs: number; songs_played: number; loved: number; rank: number | null
  first_played: string | null; last_played: string | null; story: string[]
  peak: { month: string; plays: number; pct: number } | null
  years: { year: number; plays: number; rank: number }[]; months: { month: string; plays: number }[]
  tracks: PlayedTrack[]; forgotten: PlayedTrack[]; with: { artist: string; songs: number }[]
  memories: (MemoryRef & { kind: MemoryKind; songs: number })[]; styles: string[]; country: string | null
}
export type VersionTrack = PlayedTrack & { version: string }
export type TrackVersions = { versions: VersionTrack[]; plays: number; chosen: boolean; same_title: VersionTrack[] }
export type VersionGroups = { count: number; groups: { title: string; artist: string; plays: number; versions: VersionTrack[] }[] }
export type YearReview = Omit<PeriodFacts, 'top_month'> & {
  top_month: string; year: number; years: number[]; so_far: boolean; until: string | null; plays_change_pct: number | null
  months: number[]; days: number; streak: number
  biggest_day: { date: string; plays: number; tracks: PlayedTrack[] }
  finds: PlayedTrack[]; new_favourites: { artist: string; plays: number }[]; comebacks: PlayedTrack[]
  eras: { start: string; end: string; title: string; current: boolean }[]
  memories: (MemoryRef & { kind: MemoryKind; month: string })[]
}

export type AiJob = { running: boolean; total: number; done: number; styled: number; current: string | null; last_error: string | null }
export type PhoneStatus = {
  port: number; url: string | null; qr: string | null
  tailscale: { state: 'missing' | 'off' | 'ready' | 'on'; url: string | null }
}
export type UpdateState = 'idle' | 'testing' | 'building' | 'closing' | 'installing' | 'done' | 'failed'
export type Update = { can_update: false } | {
  can_update: true; running: boolean; available: boolean; state: UpdateState; message: string; installed_at: number
}
export type Desktop = { app: boolean; start_with_windows: boolean }
export type Backups = {
  folder: string; copy_folder: string; can_manage: boolean; errors: string[]
  backups: { name: string; kind: 'auto' | 'manual' | 'upgrade' | 'restore'; taken_at_utc: string; bytes: number; here: boolean; copied: boolean }[]
}
export type NotMusic = {
  count: number; plays: number; decided: Record<string, number>
  rows: {
    artist_key: string; artist: string; songs: number; loved: number; youtube_plays: number; other_plays: number
    score: number; signs: { sign: string; label: string }[]; titles: { track_id: string; title: string }[]
  }[]
}
export type LanguageStatus = {
  songs_with_language: number; by_source: Record<string, number>; unknown: number; to_detect: number; requests: number
  key_set: boolean; job: { running: boolean; total: number; done: number; found: number; last_error: string | null }
}
export type AiStatus = {
  key_set: boolean; key_from_env: boolean; model: string; default_model: string
  to_ask: number; pending: number; accepted: number; job: AiJob
}
export type MissingStyles = {
  songs: number; artists: number; count: number; ai_pending: number
  reasons: { reason: string; label: string; artists: number; songs: number }[]
  rows: {
    artist_key: string; artist: string; reason: string; songs: number; plays: number; loved: number
    titles: { track_id: string; title: string; plays: number }[]
    ai: { styles: string[]; not_music: boolean; status: 'pending' | 'accepted' | 'rejected'; model: string | null } | null
  }[]
  ai: { key_set: boolean; model: string; job: AiJob; to_ask: number }
}

export type EvolutionData = { same_months: boolean; until: string; years: EvolutionYear[] }

export type Proposal = Track & { reason: string; proposed_at_utc: string; plays: number }

export type ReviewData = {
  matches: {
    staging_id: string
    source_type: string
    raw_text: string | null
    track: { track_id: string; artist: string; title: string } | null
    candidate: { track_id: string; artist: string; title: string } | null
    confidence: number | null
  }[]
  channels: { channel: string | null; n: number; example: string | null }[]
  ignored_channels: { channel: string; videos: number; last: string | null }[]
  totals: { matches: number; channels: number; channel_videos: number }
  categories: {
    music_videos: number; key_set: boolean; to_look_up: number
    imported: { channel: string; videos: number; example: string | null }[]
    categories: { category: number; name: string; videos: number; auto: boolean }[]
  }
}

export type SyncStatus = {
  sources: { source_type: string; last_success_at_utc: string | null; last_event_at_utc: string | null }[]
  runs: { run_id: string; source_type: string; started_at_utc: string; status: string; records_in: number; plays_added: number; duplicates_skipped: number; gap_detected: number; notes: string | null; account: string | null }[]
  latest_play: Record<string, string | null>
  warnings: string[]
  counts: { review: number; non_music: number; proposals: number }
}

export type ImportResult = {
  file: string
  source_type: string
  records_in: number
  plays_added: number
  duplicates_skipped: number
  already_imported: number
  non_music: number
  review: number
  loved: number
  gap_detected: boolean
  first_play: string | null
  last_play: string | null
  account: string | null
  notes: string[]
}

export type Account = { account: string; plays: number; first: string; last: string; platforms: string[] }

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export const UNAUTHORIZED_EVENT = 'vault:unauthorized'
export const DATA_CHANGED_EVENT = 'vault:data-changed'

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method, credentials: 'same-origin', headers: {} }
  if (body instanceof FormData) init.body = body
  else if (body !== undefined) {
    init.body = JSON.stringify(body)
    ;(init.headers as Record<string, string>)['Content-Type'] = 'application/json'
  }
  const res = await fetch(`/api${path}`, init)
  if (res.status === 401 && !path.startsWith('/auth/')) window.dispatchEvent(new Event(UNAUTHORIZED_EVENT))
  if (!res.ok) {
    let msg = res.statusText
    try {
      msg = (await res.json()).detail ?? msg
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, String(msg))
  }
  if (method !== 'GET') window.dispatchEvent(new Event(DATA_CHANGED_EVENT))
  return res.json() as Promise<T>
}

const qs = (params: Record<string, string | number | boolean | undefined>) => {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== '' && v !== false) p.set(k, String(v))
  const s = p.toString()
  return s ? `?${s}` : ''
}

export const api = {
  authStatus: () => request<{ authenticated: boolean; local: boolean; dev: boolean }>('GET', '/auth/status'),
  pair: (code: string) => request<{ ok: boolean }>('POST', '/auth/pair', { code }),
  logout: () => request<{ ok: boolean }>('POST', '/auth/logout'),

  dashboard: (f: { scope: string; start?: string; end?: string; platform?: string; account?: string }) =>
    request<Dashboard>('GET', `/dashboard${qs(f)}`),
  accounts: () => request<Account[]>('GET', '/accounts'),
  renameAccount: (name: string, newName: string) => request<Account[]>('PUT', '/accounts', { name, new_name: newName }),

  tracks: (p: { q?: string; loved?: boolean; sort?: string; limit?: number; offset?: number; tag?: string; genre?: string; style?: string; country?: string }) =>
    request<Track[]>('GET', `/tracks${qs(p)}`),
  tags: () => request<Tag[]>('GET', '/tags'),
  styles: () => request<StyleList>('GET', '/styles'),
  setTrackStyles: (id: string, styles: string[]) => request<TrackDetail>('PUT', `/tracks/${id}/styles`, { styles }),
  setArtistStyles: (artist: string, styles: string[]) =>
    request<{ ok: boolean; tracks: number }>('PUT', '/artists/styles', { artist, styles }),
  google: () => request<GoogleStatus>('GET', '/google'),
  listenbrainz: () => request<ListenBrainzStatus>('GET', '/listenbrainz'),
  setListenBrainzUser: (user: string) => request<ListenBrainzStatus>('PUT', '/listenbrainz/user', { user }),
  listenbrainzSync: () => request<ListenBrainzStatus>('POST', '/listenbrainz/sync'),
  listenbrainzSettings: (body: { account?: string; paused?: boolean }) => request<ListenBrainzStatus>('PUT', '/listenbrainz/settings', body),
  setGoogleClient: (client: string, secret = '') => request<GoogleStatus>('PUT', '/google/client', { client, secret }),
  googleConnectUrl: () => request<{ url: string }>('POST', '/google/connect'),
  googleSync: () => request<GoogleStatus>('POST', '/google/sync'),
  googleSettings: (body: { account?: string; paused?: boolean }) => request<GoogleStatus>('PUT', '/google/settings', body),
  googleDisconnect: () => request<GoogleStatus>('POST', '/google/disconnect'),
  styleSuggestions: () => request<StyleSuggestion[]>('GET', '/style-suggestions'),
  decideStyleSuggestion: (trackId: string, accept: boolean) =>
    request<{ ok: boolean }>('POST', `/style-suggestions/${trackId}`, { accept }),
  setStyleGenre: (style: string, genre: string | null) => request<StyleList>('PUT', '/styles/genre', { style, genre }),
  missingStyles: (p: { reason?: string; limit?: number; offset?: number }) => request<MissingStyles>('GET', `/styles/missing${qs(p)}`),
  phone: () => request<PhoneStatus>('GET', '/phone'),
  removeDevices: () => request<{ ok: boolean }>('DELETE', '/auth/devices'),
  update: () => request<Update>('GET', '/update'),
  startUpdate: () => request<Update>('POST', '/update'),
  desktop: () => request<Desktop>('GET', '/desktop'),
  setStartWithWindows: (on: boolean) => request<Desktop>('PUT', '/desktop', { start_with_windows: on }),
  backups: () => request<Backups>('GET', '/backups'),
  backupNow: () => request<Backups>('POST', '/backups'),
  setBackupFolder: (folder: string) => request<Backups>('PUT', '/backups/folder', { folder }),
  restoreBackup: (name: string) => request<Backups>('POST', '/backups/restore', { name }),
  notMusic: (p: { limit?: number; offset?: number }) => request<NotMusic>('GET', `/not-music${qs(p)}`),
  decideNotMusic: (artistKey: string, isMusic: boolean) =>
    request<{ artist: string; plays_removed: number; plays_kept: number; channels: string[] }>('POST', `/not-music/${encodeURIComponent(artistKey)}`, { is_music: isMusic }),
  languages: () => request<LanguageStatus>('GET', '/languages'),
  languagesStart: () => request<LanguageStatus>('POST', '/languages'),
  languagesStop: () => request<LanguageStatus>('DELETE', '/languages'),
  aiStatus: () => request<AiStatus>('GET', '/styles/ai'),
  setGeminiKey: (key: string) => request<AiStatus>('PUT', '/styles/ai/key', { key }),
  setGeminiModel: (model: string) => request<AiStatus>('PUT', '/styles/ai/model', { model }),
  aiStylesStart: () => request<AiJob>('POST', '/styles/ai'),
  aiStylesStop: () => request<AiJob>('DELETE', '/styles/ai'),
  aiStylesAcceptAll: () => request<{ accepted: number }>('POST', '/styles/ai/accept-all'),
  aiStylesDecide: (artistKey: string, accept: boolean, styles?: string[]) =>
    request<{ ok: boolean }>('POST', `/styles/ai/${encodeURIComponent(artistKey)}`, { accept, styles }),
  enrichStatus: () => request<EnrichStatus>('GET', '/enrich'),
  enrichStart: () => request<EnrichStatus>('POST', '/enrich'),
  enrichStop: () => request<EnrichStatus>('DELETE', '/enrich'),
  track: (id: string) => request<TrackDetail>('GET', `/tracks/${id}`),
  setLove: (id: string, loved: boolean) => request('PUT', `/tracks/${id}/love`, { loved }),
  patchTrack: (id: string, body: Partial<Pick<Track, 'release_year' | 'spotify_uri' | 'youtube_video_id'>>) =>
    request<Track>('PATCH', `/tracks/${id}`, body),

  proposals: () => request<Proposal[]>('GET', '/proposals'),
  decide: (id: string, action: 'accept' | 'snooze' | 'stats_only' | 'undo' | 'reset') => request('POST', `/proposals/${id}`, { action }),
  board: () => request<BoardData>('GET', '/board'),
  playlists: () => request<PlaylistOverview>('GET', '/playlists'),
  playlist: (kind: string, q: PlaylistQuery) => request<Playlist>('GET', `/playlists/${kind}${qs(q)}`),
  myPlaylists: (trackId?: string) => request<MyPlaylistCard[]>('GET', `/my-playlists${qs({ track_id: trackId })}`),
  myPlaylist: (id: string) => request<MyPlaylistDetail>('GET', `/my-playlists/${id}`),
  createPlaylist: (title: string, from: { track_ids?: string[]; source?: PlaylistSource } = {}) =>
    request<MyPlaylistDetail>('POST', '/my-playlists', { title, ...from }),
  patchPlaylist: (id: string, body: { title?: string; track_ids?: string[] }) => request<MyPlaylistDetail>('PATCH', `/my-playlists/${id}`, body),
  deletePlaylist: (id: string) => request('DELETE', `/my-playlists/${id}`),
  addToPlaylist: (id: string, trackId: string) => request<MyPlaylistDetail>('PUT', `/my-playlists/${id}/tracks/${trackId}`),
  removeFromPlaylist: (id: string, trackId: string) => request<MyPlaylistDetail>('DELETE', `/my-playlists/${id}/tracks/${trackId}`),
  search: (q: string) => request<SearchResults>('GET', `/search${qs({ q })}`),
  artist: (name: string) => request<ArtistPage>('GET', `/artists/${encodeURIComponent(name)}`),
  trackVersions: (id: string) => request<TrackVersions>('GET', `/tracks/${id}/versions`),
  chooseVersion: (id: string, body: { same_as?: string; automatic?: boolean }) => request('PUT', `/tracks/${id}/versions`, body),
  versions: (limit: number) => request<VersionGroups>('GET', `/versions?limit=${limit}`),
  yearReview: (year?: number) => request<YearReview | null>('GET', `/year${qs({ year })}`),
  undatedMemories: () => request<UndatedMemory[]>('GET', '/undated-memories'),
  dateMemory: (id: string, month: string | null) => request('POST', `/undated-memories/${id}`, { month }),
  evolution: (sameMonths: boolean) => request<EvolutionData>('GET', `/evolution?same_months=${sameMonths}`),

  memories: (q = '', kind = '') => request<Memory[]>('GET', `/memories${qs({ q, kind })}`),
  memory: (id: string) => request<MemoryDetail>('GET', `/memories/${id}`),
  addParent: (id: string, parentId: string) => request<MemoryDetail>('POST', `/memories/${id}/parents`, { parent_id: parentId }),
  removeParent: (id: string, parentId: string) => request<MemoryDetail>('DELETE', `/memories/${id}/parents/${parentId}`),
  eras: () => request<Era[]>('GET', '/eras'),
  nameEra: (start: string, title: string) => request('PUT', `/eras/${start}`, { title }),
  moments: () => request<{ count: number; moments: Moment[] }>('GET', '/moments'),
  answerMoment: (body: { key: string; skip?: boolean; memory_id?: string; title?: string; kind?: MemoryKind; notes?: string; month?: string }) =>
    request<{ memory_id: string | null }>('POST', '/moments', body),
  onThisDay: (day?: string) => request<OnThisDay>('GET', `/on-this-day${day ? `?day=${day}` : ''}`),
  peopleAndPlaces: () => request<PersonOrPlace[]>('GET', '/people-and-places'),
  memoryStory: (id: string) => request<MemoryStory>('GET', `/memories/${id}/story`),
  letter: (month?: string) => request<Letter | null>('GET', `/letter${month ? `?month=${month}` : ''}`),
  capsules: () => request<Capsule[]>('GET', '/capsules'),
  sealCapsule: (body: { title: string; message: string; opens_on: string }) => request('POST', '/capsules', body),
  openCapsule: (id: string) => request<Capsule>('POST', `/capsules/${id}/open`),
  deleteCapsule: (id: string) => request('DELETE', `/capsules/${id}`),
  memorySuggestions: () => request<MemorySuggestion[]>('GET', '/memory-suggestions'),
  decideMemorySuggestion: (s: MemorySuggestion, action: 'accept' | 'reverse' | 'ignore') =>
    request<MemorySuggestion[]>('POST', '/memory-suggestions', { parent_id: s.parent_id, child_id: s.child_id, action }),
  createMemory: (body: Partial<Memory> & { title: string; track_ids?: string[] }) =>
    request<Memory & { tracks: Track[] }>('POST', '/memories', body),
  patchMemory: (id: string, body: Partial<Memory>) => request<Memory & { tracks: Track[] }>('PATCH', `/memories/${id}`, body),
  deleteMemory: (id: string) => request('DELETE', `/memories/${id}`),
  linkTrack: (memoryId: string, trackId: string) =>
    request<Memory & { tracks: Track[] }>('POST', `/memories/${memoryId}/tracks`, { track_id: trackId }),
  unlinkTrack: (memoryId: string, trackId: string) =>
    request<Memory & { tracks: Track[] }>('DELETE', `/memories/${memoryId}/tracks/${trackId}`),

  review: () => request<ReviewData>('GET', '/review'),
  resolve: (id: string, action: string, artist?: string, title?: string) =>
    request('POST', `/review/${id}`, { action, artist, title }),
  removeImportedChannel: (channel: string) => request<{ updated: number }>('POST', '/review-categories/remove-channel', { channel }),
  undoIgnoredCategory: (category: number) => request<{ updated: number }>('POST', '/review-categories/undo', { category }),
  undoIgnoredChannel: (channel: string) => request<{ updated: number }>('POST', '/review-channels/undo', { channel }),
  decideChannel: (channel: string | null, is_music: boolean) =>
    request<{ updated: number }>('POST', '/review-channels', { channel, is_music }),

  /** Upload with progress (fetch can't report upload progress, XHR can). onProgress gets 0..1;
   *  once the bytes are sent the server is still importing, so the caller shows "Importing…". */
  upload: (file: File, onProgress?: (fraction: number) => void, account = '') =>
    new Promise<ImportResult[]>((resolve, reject) => {
      const fd = new FormData()
      fd.append('file', file)
      fd.append('account', account)
      const xhr = new XMLHttpRequest()
      xhr.open('POST', '/api/imports')
      xhr.withCredentials = true
      xhr.upload.onprogress = (e) => e.lengthComputable && onProgress?.(e.loaded / e.total)
      xhr.onload = () => {
        if (xhr.status === 401) window.dispatchEvent(new Event(UNAUTHORIZED_EVENT))
        let body: unknown = null
        try {
          body = JSON.parse(xhr.responseText)
        } catch {
          /* not JSON */
        }
        if (xhr.status >= 200 && xhr.status < 300) {
          window.dispatchEvent(new Event(DATA_CHANGED_EVENT))
          resolve(body as ImportResult[])
        } else {
          reject(new ApiError(xhr.status, String((body as { detail?: string } | null)?.detail ?? xhr.statusText)))
        }
      }
      xhr.onerror = () => reject(new ApiError(0, 'Network error — is the vault still running on the PC?'))
      xhr.send(fd)
    }),
  sync: () => request<SyncStatus>('GET', '/sync'),
  settings: () => request<Record<string, string>>('GET', '/settings'),
  youtubeStatus: () => request<YoutubeStatus>('GET', '/youtube/durations'),
  setYoutubeKey: (key: string) => request<YoutubeStatus>('PUT', '/youtube/key', { key }),
  fetchYoutubeDurations: () =>
    request<{ requested: number; fetched: number; unavailable: number; calls: number; error: string | null;
      music_by_category: number; ignored_by_category: number; status: YoutubeStatus }>('POST', '/youtube/durations'),
  saveSettings: (s: Record<string, string>) => request<Record<string, string>>('PUT', '/settings', s),
}
