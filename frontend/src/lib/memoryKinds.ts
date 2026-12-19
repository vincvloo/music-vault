import type { MemoryKind } from './api'

export const KIND: Record<MemoryKind, { icon: string; label: string; plural: string }> = {
  place: { icon: '📍', label: 'Place', plural: 'Places' },
  person: { icon: '👤', label: 'Person', plural: 'People' },
  event: { icon: '🎉', label: 'Event', plural: 'Events' },
  period: { icon: '🗓', label: 'Period', plural: 'Periods' },
  other: { icon: '✎', label: 'Other', plural: 'Other' },
}
export const KINDS = Object.keys(KIND) as MemoryKind[]
