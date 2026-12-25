// Stroke icons (24px grid). Decorative: the link or button carries the name.
const P = { width: 22, height: 22, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 1.8,
  strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const, 'aria-hidden': true }

export const IconBoard = () => <svg {...P}><rect x="3" y="3" width="7" height="9" rx="1.5" /><rect x="14" y="3" width="7" height="5" rx="1.5" /><rect x="14" y="12" width="7" height="9" rx="1.5" /><rect x="3" y="16" width="7" height="5" rx="1.5" /></svg>
export const IconStats = () => <svg {...P}><path d="M4 20V10M10 20V4M16 20v-7M22 20H2" /></svg>
export const IconHeart = () => <svg {...P}><path d="M12 20s-7-4.4-8.8-8.6C2 8.4 4 5 7.2 5c1.9 0 3.3 1 4.8 2.6C13.5 6 14.9 5 16.8 5 20 5 22 8.4 20.8 11.4 19 15.6 12 20 12 20z" /></svg>
export const IconSpark = () => <svg {...P}><path d="M12 3l2.4 5.4L20 9l-4.2 3.8L17 18.5 12 15.6 7 18.5l1.2-5.7L4 9l5.6-.6z" /></svg>
export const IconNote = () => <svg {...P}><path d="M9 18V5l12-2v13" /><circle cx="6" cy="18" r="3" /><circle cx="18" cy="16" r="3" /></svg>
export const IconMemory = () => <svg {...P}><path d="M4 4h16v12H8l-4 4z" /></svg>
export const IconPlay = ({ size = 14 }: { size?: number }) => <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M7 4l13 8-13 8z" /></svg>
export const Logo = () => <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="var(--accent)" strokeWidth="2" aria-hidden="true"><circle cx="12" cy="12" r="9" /><circle cx="12" cy="12" r="2.5" /></svg>
export const IconList = () => <svg {...P}><path d="M4 6h12M4 12h12M4 18h8" /><path d="M18 15v6l4-3z" fill="currentColor" /></svg>
export const IconSearch = () => <svg {...P}><circle cx="11" cy="11" r="7" /><path d="M20 20l-4-4" /></svg>
