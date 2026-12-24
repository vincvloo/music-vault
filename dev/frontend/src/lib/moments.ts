import type { Moment } from './api'
import { fmtDate, fmtInt, fmtMonth } from './format'

/** What the vault noticed, in one sentence. */
export function momentText(m: Moment): string {
  switch (m.type) {
    case 'song': return `You played “${m.tracks[0].title}” by ${m.tracks[0].artist} ${m.plays} times around ${fmtMonth(m.month)}.`
    case 'artist': return `In ${fmtMonth(m.month)}, ${m.artist} was ${m.pct} % of what you played.`
    case 'day': return `On ${fmtDate(m.date)} you played ${fmtInt(m.plays)} songs in one day.`
    case 'when': return `When was “${m.title}”? You played its songs most in ${fmtMonth(m.month)}.`
  }
}
