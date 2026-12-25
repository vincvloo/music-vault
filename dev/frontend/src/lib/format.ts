export const fmtInt = (n: number) => n.toLocaleString()

export function fmtDate(iso: string | null | undefined, withTime = false): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return withTime
    ? d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
    : d.toLocaleDateString(undefined, { dateStyle: 'medium' })
}

export function fmtMonth(ym: string): string {
  const [y, m] = ym.split('-').map(Number)
  return new Date(y, m - 1, 1).toLocaleDateString(undefined, { month: 'short', year: 'numeric' })
}

export function daysAgo(iso: string | null | undefined): string {
  if (!iso) return 'never'
  const days = Math.floor((Date.now() - new Date(iso).getTime()) / 86_400_000)
  if (days <= 0) return 'today'
  if (days === 1) return 'yesterday'
  return `${days} days ago`
}

export const PLATFORM_LABEL: Record<string, string> = {
  spotify: 'Spotify',
  youtube: 'YouTube',
  youtube_music: 'YouTube Music',
  other: 'Other',
}

/** "BE" -> "Belgium". MusicBrainz also uses XW (worldwide) and XE (Europe). */
export function countryName(code: string | null | undefined): string {
  if (!code) return '—'
  if (code === 'XW') return 'Worldwide'
  if (code === 'XE') return 'Europe'
  try { return new Intl.DisplayNames(['en'], { type: 'region' }).of(code) ?? code } catch { return code }
}

/** Flag emoji from a two-letter country code ("" for codes that aren't countries). */
export function flag(code: string | null | undefined): string {
  if (!code || !/^[A-Z]{2}$/.test(code) || code.startsWith('X')) return ''
  if (/Windows/.test(navigator.userAgent)) return ''   // Windows shows flag emojis as two letters
  return String.fromCodePoint(...[...code].map((c) => 0x1f1a5 + c.charCodeAt(0)))
}


export const artistUrl = (name: string) => `/artists/${encodeURIComponent(name)}`

/** "BABYMETAL feat. Electric Callboy": the main artist plus the featured ones. */
export function artistLine(t: { artist: string; featured_json?: string | null }): string {
  let featured: string[] = []
  try { featured = t.featured_json ? JSON.parse(t.featured_json) : [] } catch { featured = [] }
  return featured.length ? `${t.artist} feat. ${featured.join(', ')}` : t.artist
}
