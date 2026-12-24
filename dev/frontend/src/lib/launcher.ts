// Smart launcher: build deep links for a track. See docs/metrics-and-dashboard.md.
import type { Track } from './api'

export type Target = 'spotify' | 'ytmusic' | 'youtube'

export const TARGET_LABEL: Record<Target, string> = {
  spotify: 'Spotify',
  ytmusic: 'YT Music',
  youtube: 'YouTube',
}

const isMobile = () => /Android|iPhone|iPad/i.test(navigator.userAgent)

export function linkFor(t: Pick<Track, 'spotify_uri' | 'youtube_video_id' | 'search_fallback'>, target: Target): string {
  const q = encodeURIComponent(t.search_fallback)
  if (target === 'spotify') {
    if (t.spotify_uri) {
      const id = t.spotify_uri.split(':').pop()
      // The app URI opens the Spotify app on Android; on desktop the web link is safer.
      return isMobile() ? t.spotify_uri : `https://open.spotify.com/track/${id}`
    }
    return `https://open.spotify.com/search/${q}`
  }
  if (target === 'ytmusic') {
    return t.youtube_video_id
      ? `https://music.youtube.com/watch?v=${t.youtube_video_id}`
      : `https://music.youtube.com/search?q=${q}`
  }
  return t.youtube_video_id
    ? `https://www.youtube.com/watch?v=${t.youtube_video_id}`
    : `https://www.youtube.com/results?search_query=${q}`
}

/** Whether the link goes straight to the track (true) or to a search (false). */
export function isDirect(t: Pick<Track, 'spotify_uri' | 'youtube_video_id'>, target: Target): boolean {
  return target === 'spotify' ? !!t.spotify_uri : !!t.youtube_video_id
}

const KEY = 'vault.defaultTarget'

export function defaultTarget(): Target {
  const saved = localStorage.getItem(KEY) as Target | null
  return saved ?? 'ytmusic'
}

export function setDefaultTarget(t: Target) {
  localStorage.setItem(KEY, t)
}

/** Plays these videos one after the other (YouTube takes 50 at most). */
export function youtubeQueue(ids: string[]) {
  return `https://www.youtube.com/watch_videos?video_ids=${ids.slice(0, 50).join(',')}`
}
