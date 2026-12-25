import type { YearReview } from './api'
import { fmtInt } from './format'

/* The year's images. Drawn on a canvas: what you see is the file you save. Memories are never drawn here. */

export const W = 1080, H = 1350
const PAD = 84
const INK = '#ECEAE4', SOFT = '#A3A19B', GROUND = '#101114', BAR = '#4C8DDB', TRACK = '#1E2127', AMBER = '#F0A84B'
const DISPLAY = '"Space Grotesk"', TEXT = '"Inter Variable"'
type Ctx = CanvasRenderingContext2D
export type Poster = { id: string; label: string; draw: (c: Ctx) => void }

export const loadFonts = () => Promise.all([`700 80px ${DISPLAY}`, `600 40px ${DISPLAY}`, `400 30px ${TEXT}`].map((f) => document.fonts.load(f, 'Aé0')))

function text(c: Ctx, s: string, x: number, y: number, o: { size?: number; weight?: number; color?: string; font?: string; max?: number; align?: CanvasTextAlign } = {}) {
  const { size = 34, weight = 400, color = INK, font = TEXT, max = W - PAD - x, align = 'left' } = o
  c.font = `${weight} ${size}px ${font}, system-ui, sans-serif`
  c.fillStyle = color
  c.textAlign = align
  let shown = s
  if (c.measureText(s).width > max) {
    const chars = [...s]
    while (chars.length && c.measureText(`${chars.join('')}…`).width > max) chars.pop()
    shown = `${chars.join('').trimEnd()}…`
  }
  c.fillText(shown, x, y)
}

function wrap(c: Ctx, s: string, y: number, size = 38, color = INK) {
  c.font = `400 ${size}px ${TEXT}, system-ui, sans-serif`
  const lines: string[] = ['']
  for (const word of s.split(' ')) {
    const next = `${lines[lines.length - 1]} ${word}`.trim()
    if (c.measureText(next).width > W - 2 * PAD) lines.push(word)
    else lines[lines.length - 1] = next
  }
  lines.forEach((l, i) => text(c, l, PAD, y + i * size * 1.45, { size, color, max: W - 2 * PAD + 4 }))
  return y + lines.length * size * 1.45
}

function box(c: Ctx, x: number, y: number, w: number, h: number, color: string, r = 8) {
  c.fillStyle = color
  c.beginPath()
  c.roundRect(x, y, Math.max(w, 4), Math.max(h, 4), r)
  c.fill()
}

function frame(c: Ctx, year: string, title: string) {
  c.fillStyle = GROUND
  c.fillRect(0, 0, W, H)
  c.textBaseline = 'alphabetic'
  text(c, year, PAD, 130, { size: 34, weight: 600, font: DISPLAY, color: SOFT })
  text(c, title, PAD, 220, { size: 76, weight: 700, font: DISPLAY })
  c.strokeStyle = AMBER
  c.lineWidth = 5
  for (const r of [22, 6]) { c.beginPath(); c.arc(PAD + 24, H - 84, r, 0, 2 * Math.PI); c.stroke() }
  text(c, 'Music Vault', PAD + 64, H - 72, { size: 32, weight: 600, font: DISPLAY, color: SOFT })
}

function ranking(c: Ctx, rows: { name: string; note: string; value: number }[], top = 330) {
  const max = Math.max(...rows.map((r) => r.value), 1), step = 168
  rows.forEach((r, i) => {
    const y = top + i * step
    text(c, String(i + 1), PAD, y + 12, { size: 52, weight: 700, font: DISPLAY, color: SOFT })
    text(c, r.name, PAD + 72, y, { size: 44, weight: 600, font: DISPLAY, max: W - 2 * PAD - 72 - 130 })
    text(c, fmtInt(r.value), W - PAD, y, { size: 38, weight: 600, font: DISPLAY, align: 'right', max: 140 })
    if (r.note) text(c, r.note, PAD + 72, y + 42, { size: 30, color: SOFT, max: W - 2 * PAD - 72 })
    const at = y + (r.note ? 60 : 26)
    box(c, PAD + 72, at, W - 2 * PAD - 72, 14, TRACK, 7)
    box(c, PAD + 72, at, ((W - 2 * PAD - 72) * r.value) / max, 14, BAR, 7)
  })
}

const MONTHS = Array.from({ length: 12 }, (_, m) => new Date(2024, m, 1).toLocaleDateString('en', { month: 'long' }))
const day = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString('en', { day: 'numeric', month: 'long' })

export function posters(y: YearReview): Poster[] {
  const year = y.so_far ? `${y.year}, so far` : String(y.year)
  const out: Poster[] = [{
    id: 'numbers', label: `${year}: ${fmtInt(y.plays)} plays, ${fmtInt(Math.round(y.hours))} hours, ${fmtInt(y.songs)} songs, ${fmtInt(y.artists)} artists.`,
    draw: (c) => {
      frame(c, year, 'My year in music')
      const cells: [string, string][] = [[fmtInt(y.plays), 'plays'], [fmtInt(Math.round(y.hours)), 'hours'], [fmtInt(y.songs), 'songs'], [fmtInt(y.artists), 'artists']]
      cells.forEach(([n, l], i) => {
        const x = PAD + (i % 2) * 470, at = 420 + Math.floor(i / 2) * 230
        text(c, n, x, at, { size: 116, weight: 700, font: DISPLAY, max: 440 })
        text(c, l, x, at + 52, { size: 36, color: SOFT })
      })
      wrap(c, `Music on ${y.days} days, ${y.streak} of them in a row.`
        + (y.plays_change_pct === null ? '' : ` ${Math.abs(y.plays_change_pct)} % ${y.plays_change_pct >= 0 ? 'more' : 'fewer'} plays than ${y.so_far ? 'at this time last year' : `in ${y.year - 1}`}.`), 940)
    },
  }, {
    id: 'artists', label: `Top artists: ${y.top_artists.map((a) => a.artist).join(', ')}.`,
    draw: (c) => { frame(c, year, 'My artists'); ranking(c, y.top_artists.map((a) => ({ name: a.artist, note: '', value: a.plays }))) },
  }, {
    id: 'songs', label: `Top songs: ${y.top_tracks.map((t) => `${t.title} by ${t.artist}`).join(', ')}.`,
    draw: (c) => { frame(c, year, 'My songs'); ranking(c, y.top_tracks.map((t) => ({ name: t.title, note: t.artist, value: t.plays }))) },
  }, {
    id: 'months', label: `Plays by month: ${y.months.map((n, i) => `${MONTHS[i]} ${n}`).join(', ')}.`,
    draw: (c) => {
      frame(c, year, 'Month by month')
      const max = Math.max(...y.months, 1), w = (W - 2 * PAD) / 12, base = 840
      y.months.forEach((n, i) => {
        const h = (460 * n) / max
        if (n) box(c, PAD + i * w + 6, base - h, w - 12, h, BAR)
        else box(c, PAD + i * w + 6, base - 4, w - 12, 4, TRACK, 2)
        text(c, MONTHS[i][0], PAD + i * w + w / 2, base + 44, { size: 28, color: SOFT, align: 'center', max: w })
      })
      const top = y.months.indexOf(max)
      text(c, fmtInt(max), PAD + top * w + w / 2, base - 478, { size: 32, weight: 600, font: DISPLAY, align: 'center', max: 200 })
      wrap(c, `${MONTHS[top]} was the loudest month. My biggest day was ${day(y.biggest_day.date)}, with ${fmtInt(y.biggest_day.plays)} plays.`, 990)
    },
  }]
  if (y.genres.length) out.push({
    id: 'genres', label: `Genres: ${y.genres.map((g) => `${g.genre} ${g.pct} %`).join(', ')}.`,
    draw: (c) => {
      frame(c, year, 'My sound')
      const max = Math.max(...y.genres.map((g) => g.pct), 1)
      y.genres.forEach((g, i) => {
        const at = 340 + i * 130
        text(c, g.genre, PAD, at, { size: 44, weight: 600, font: DISPLAY, max: 700 })
        text(c, `${g.pct} %`, W - PAD, at, { size: 40, weight: 600, font: DISPLAY, align: 'right', max: 180 })
        box(c, PAD, at + 24, W - 2 * PAD, 20, TRACK, 10)
        box(c, PAD, at + 24, ((W - 2 * PAD) * g.pct) / max, 20, BAR, 10)
      })
      wrap(c, `${y.clock_label}: most plays around ${y.peak_hour}:00.${y.decade ? ` ${y.decade.pct} % of it from the ${y.decade.decade}s.` : ''}`, 940)
    },
  })
  if (y.finds.length) out.push({
    id: 'finds', label: `Discoveries: ${y.finds.map((t) => `${t.title} by ${t.artist}`).join(', ')}.`,
    draw: (c) => { frame(c, year, 'My discoveries'); ranking(c, y.finds.map((t) => ({ name: t.title, note: t.artist, value: t.plays }))) },
  })
  return out
}
