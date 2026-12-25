// Small hand-rolled SVG charts following the dataviz method:
// thin marks, rounded data-ends anchored to the baseline, 2px gaps, recessive grid,
// hover tooltips, a legend for >= 2 series, and a table view for every chart.
import { useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'

export const SERIES = Array.from({ length: 8 }, (_, i) => `var(--series-${i + 1})`)

/* ---------------------------------------------------------------- tooltip */
type Tip = { x: number; y: number; content: ReactNode } | null

function useTooltip() {
  const [tip, setTip] = useState<Tip>(null)
  const show = (e: React.MouseEvent | React.PointerEvent, content: ReactNode) =>
    setTip({ x: e.clientX, y: e.clientY, content })
  const hide = () => setTip(null)
  const node = tip ? (
    <div
      className="tooltip"
      style={{
        left: Math.min(tip.x + 12, window.innerWidth - 270),
        top: tip.y + 14 > window.innerHeight - 80 ? tip.y - 60 : tip.y + 14,
      }}
    >
      {tip.content}
    </div>
  ) : null
  return { show, hide, node }
}

function useWidth<T extends HTMLElement>(fallback = 600) {
  const ref = useRef<T>(null)
  const [w, setW] = useState(fallback)
  useLayoutEffect(() => {
    if (!ref.current) return
    const ro = new ResizeObserver(([e]) => setW(Math.max(200, e.contentRect.width)))
    ro.observe(ref.current)
    return () => ro.disconnect()
  }, [])
  return [ref, w] as const
}

function niceMax(v: number) {
  if (v <= 0) return 1
  const p = 10 ** Math.floor(Math.log10(v))
  for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= v) return m * p
  return 10 * p
}

/** Bar path with rounded top corners (data end) and a square base on the baseline. */
function barPath(x: number, y: number, w: number, h: number, r = 4) {
  if (h <= 0) return ''
  const rr = Math.min(r, w / 2, h)
  return `M${x},${y + h}V${y + rr}Q${x},${y} ${x + rr},${y}H${x + w - rr}Q${x + w},${y} ${x + w},${y + rr}V${y + h}Z`
}

function TableView({ head, rows }: { head: string[]; rows: (string | number)[][] }) {
  return (
    <details className="table-view">
      <summary>Table view</summary>
      <table>
        <thead>
          <tr>{head.map((h) => <th key={h}>{h}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </details>
  )
}

export function Legend({ items }: { items: { label: string; color: string }[] }) {
  return (
    <div className="legend">
      {items.map((i) => (
        <span key={i.label}>
          <span className="swatch" style={{ background: i.color }} />
          {i.label}
        </span>
      ))}
    </div>
  )
}

/* ---------------------------------------------------------------- column chart (stacked optional) */
export type Column = { label: string; tipLabel?: string; values: number[] }

export function Columns({
  data,
  series,
  height = 180,
  unit = 'plays',
}: {
  data: Column[]
  series: string[] // names; colors follow the fixed slot order
  height?: number
  unit?: string
}) {
  const [ref, width] = useWidth<HTMLDivElement>()
  const tip = useTooltip()
  if (!data.length) return <div className="empty small">No data in this range.</div>
  const padL = 36, padB = 22, padT = 6
  const innerW = width - padL, innerH = height - padB - padT
  const totals = data.map((d) => d.values.reduce((a, b) => a + b, 0))
  const max = niceMax(Math.max(...totals))
  const step = innerW / data.length
  const gap = Math.min(2, step * 0.2) + (step > 14 ? step * 0.18 : 0)
  const bw = Math.max(1, step - gap)
  const ticks = [0, max / 2, max]
  const labelEvery = Math.ceil(data.length / Math.max(1, Math.floor(innerW / 60)))
  return (
    <div ref={ref}>
      <svg className="chart" width={width} height={height} role="img" aria-label={`Column chart of ${unit}`}>
        {ticks.map((t) => {
          const y = padT + innerH - (t / max) * innerH
          return (
            <g key={t}>
              <line className="grid-line" x1={padL} x2={width} y1={y} y2={y} />
              <text x={padL - 6} y={y + 4} textAnchor="end">{Math.round(t).toLocaleString()}</text>
            </g>
          )
        })}
        {data.map((d, i) => {
          const x = padL + i * step + gap / 2
          let acc = 0
          const segs = d.values.map((v, s) => {
            const h = (v / max) * innerH
            const y = padT + innerH - acc - h
            acc += h
            const isTop = d.values.slice(s + 1).every((n) => n === 0)
            // 2px surface gap between stacked segments
            const segH = !isTop && h > 2 ? h - 2 : h
            return v > 0 ? (
              <path key={s} d={isTop ? barPath(x, y, bw, h) : `M${x},${y + (h - segH)}h${bw}v${segH}h${-bw}Z`} fill={SERIES[s % 8]} />
            ) : null
          })
          return (
            <g key={d.label}>
              {segs}
              <rect
                x={padL + i * step} y={padT} width={step} height={innerH} fill="transparent"
                onMouseMove={(e) =>
                  tip.show(e, (
                    <div>
                      <strong>{d.tipLabel ?? d.label}</strong>
                      {series.length > 1
                        ? d.values.map((v, s) => v > 0 && <div key={s}>{series[s]}: {v.toLocaleString()}</div>)
                        : <div>{totals[i].toLocaleString()} {unit}</div>}
                    </div>
                  ))
                }
                onMouseLeave={tip.hide}
              />
              {i % labelEvery === 0 && (
                <text x={x + bw / 2} y={height - 6} textAnchor="middle">{d.label}</text>
              )}
            </g>
          )
        })}
      </svg>
      {series.length > 1 && <Legend items={series.map((s, i) => ({ label: s, color: SERIES[i % 8] }))} />}
      <TableView
        head={['', ...series]}
        rows={data.map((d) => [d.tipLabel ?? d.label, ...d.values.map((v) => v.toLocaleString())])}
      />
      {tip.node}
    </div>
  )
}

/* ---------------------------------------------------------------- horizontal bars */
export function HBars({ items, unit = 'plays' }: { items: { label: string; value: number; to?: string }[]; unit?: string }) {
  const tip = useTooltip()
  if (!items.length) return <div className="empty small">No data.</div>
  const max = Math.max(...items.map((i) => i.value))
  const total = items.reduce((a, b) => a + b.value, 0)
  return (
    <div className="stack" style={{ gap: 8 }}>
      {items.map((i) => (
        <div key={i.label} onMouseMove={(e) => tip.show(e, <div><strong>{i.label}</strong><div>{i.value.toLocaleString()} {unit} · {Math.round((100 * i.value) / total)}%</div></div>)} onMouseLeave={tip.hide}>
          <div className="spread small">
            {i.to ? <Link className="ellipsis" style={{ color: 'inherit' }} to={i.to}>{i.label}</Link> : <span className="ellipsis">{i.label}</span>}
            <span className="num">{i.value.toLocaleString()}</span>
          </div>
          <svg className="chart" height={8} width="100%" preserveAspectRatio="none" viewBox="0 0 100 8" aria-hidden>
            <rect x={0} y={0} width={100} height={8} rx={4} fill="var(--surface-2)" />
            <rect x={0} y={0} width={Math.max(1, (100 * i.value) / max)} height={8} rx={4} fill={SERIES[0]} />
          </svg>
        </div>
      ))}
      {tip.node}
    </div>
  )
}

/* ---------------------------------------------------------------- 7x24 heatmap */
const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

export function Heatmap({ grid }: { grid: number[][] }) {
  const [ref, width] = useWidth<HTMLDivElement>()
  const tip = useTooltip()
  const max = Math.max(1, ...grid.flat())
  const padL = 34, padT = 16
  const cell = Math.max(8, Math.min(26, (width - padL) / 24))
  const height = padT + cell * 7 + 4
  const level = (v: number) => (v === 0 ? 0 : Math.min(7, 1 + Math.floor((v / max) * 6.999)))
  return (
    <div ref={ref}>
      <svg className="chart" width={width} height={height} role="img" aria-label="Listening by weekday and hour">
        {[0, 6, 12, 18].map((h) => (
          <text key={h} x={padL + h * cell + cell / 2} y={11} textAnchor="middle">{String(h).padStart(2, '0')}h</text>
        ))}
        {grid.map((row, d) => (
          <g key={d}>
            <text x={padL - 6} y={padT + d * cell + cell / 2 + 4} textAnchor="end">{DAYS[d]}</text>
            {row.map((v, h) => (
              <rect
                key={h} x={padL + h * cell + 1} y={padT + d * cell + 1} width={cell - 2} height={cell - 2} rx={3}
                fill={`var(--seq-${level(v)})`}
                onMouseMove={(e) => tip.show(e, <div><strong>{DAYS[d]} {String(h).padStart(2, '0')}:00</strong><div>{v.toLocaleString()} plays</div></div>)}
                onMouseLeave={tip.hide}
              />
            ))}
          </g>
        ))}
      </svg>
      <div className="legend">
        <span>Fewer</span>
        {[1, 2, 3, 4, 5, 6, 7].map((l) => <span key={l} className="swatch" style={{ background: `var(--seq-${l})`, marginRight: 0 }} />)}
        <span>More</span>
      </div>
      <TableView head={['Day', ...Array.from({ length: 24 }, (_, h) => `${h}h`)]} rows={grid.map((r, d) => [DAYS[d], ...r])} />
      {tip.node}
    </div>
  )
}

/* ---------------------------------------------------------------- recurrence vs love matrix */
export type MatrixPoint = { track_id: string; artist: string; title: string; plays: number; loved: number; memories: number }

function jitter(id: string) {
  let h = 0
  for (const c of id) h = (h * 31 + c.charCodeAt(0)) | 0
  return ((h >>> 0) % 1000) / 1000 - 0.5
}

export function LoveMatrix({ points, onSelect }: { points: MatrixPoint[]; onSelect?: (id: string) => void }) {
  const [ref, width] = useWidth<HTMLDivElement>()
  const tip = useTooltip()
  if (!points.length) return <div className="empty small">No tracks yet.</div>
  const height = 300, padL = 36, padB = 26, padT = 18
  const innerW = width - padL - 8, innerH = height - padB - padT
  const maxPlays = Math.max(2, ...points.map((p) => p.plays))
  const lx = (v: number) => padL + (Math.log10(1 + v) / Math.log10(1 + maxPlays)) * innerW
  // y: unloved in the bottom band, loved in the top band, rising with memory count
  const maxMem = Math.max(1, ...points.map((p) => p.memories))
  const ly = (p: MatrixPoint) => {
    const band = innerH / 2
    const within = p.loved ? 0.15 + 0.7 * (p.memories / maxMem) : 0.5
    const base = p.loved ? padT : padT + band
    return base + band - within * band + jitter(p.track_id) * band * 0.5
  }
  const sorted = [...points].map((p) => p.plays).sort((a, b) => a - b)
  const median = sorted[Math.floor(sorted.length / 2)] ?? 1
  const midX = lx(Math.max(median, 3))
  const midY = padT + innerH / 2
  const xTicks = [1, 10, 100, 1000, 10000].filter((t) => t <= maxPlays * 1.2)
  const quad = (x: number, y: number, label: string, anchor: 'start' | 'end') => (
    <text x={x} y={y} textAnchor={anchor} style={{ fontWeight: 600 }}>{label}</text>
  )
  return (
    <div ref={ref}>
      <svg className="chart" width={width} height={height} role="img" aria-label="Recurrence versus love matrix">
        <line className="grid-line" x1={midX} x2={midX} y1={padT} y2={padT + innerH} strokeDasharray="3 3" />
        <line className="grid-line" x1={padL} x2={padL + innerW} y1={midY} y2={midY} strokeDasharray="3 3" />
        {quad(padL + 4, padT - 4, 'Quiet Anchors', 'start')}
        {quad(padL + innerW, padT - 4, 'Loved Staples', 'end')}
        {quad(padL + 4, padT + innerH - 4, 'Transitory', 'start')}
        {quad(padL + innerW, padT + innerH - 4, 'Passive Utility', 'end')}
        {xTicks.map((t) => (
          <text key={t} x={lx(t)} y={height - 8} textAnchor="middle">{t.toLocaleString()}</text>
        ))}
        <text x={padL - 6} y={padT + innerH / 4} textAnchor="end">♥</text>
        {points.map((p) => (
          <circle
            key={p.track_id} cx={lx(p.plays)} cy={ly(p)} r={4.5}
            fill={p.loved ? SERIES[4] : SERIES[0]} stroke="var(--surface-1)" strokeWidth={2}
            style={{ cursor: onSelect ? 'pointer' : 'default' }}
            onMouseMove={(e) => tip.show(e, (
              <div>
                <strong>{p.title}</strong>
                <div className="muted">{p.artist}</div>
                <div>{p.plays.toLocaleString()} plays · {p.loved ? 'loved' : 'not loved'} · {p.memories} memories</div>
              </div>
            ))}
            onMouseLeave={tip.hide}
            onClick={() => onSelect?.(p.track_id)}
          />
        ))}
      </svg>
      <Legend items={[{ label: 'Loved', color: SERIES[4] }, { label: 'Not loved', color: SERIES[0] }]} />
      <div className="small muted">Horizontal: plays (log scale). Vertical: loved tracks on top, higher with more memories.</div>
      <TableView
        head={['Track', 'Artist', 'Plays', 'Loved', 'Memories']}
        rows={points.slice(0, 200).map((p) => [p.title, p.artist, p.plays, p.loved ? 'yes' : 'no', p.memories])}
      />
      {tip.node}
    </div>
  )
}

/* ---------------------------------------------------------------- grid heatmap (rows × columns) */
/** One-hue heatmap for any rows × columns table, e.g. listening year × release decade.
 *  Each cell shows `values[r][c]` (already a share or a count); `fmt` formats it. */
export function GridHeat({ rows, cols, values, fmt, label, caption }: {
  rows: string[]; cols: string[]; values: number[][]; fmt: (v: number) => string; label: string; caption?: (r: number) => string
}) {
  const [ref, width] = useWidth<HTMLDivElement>()
  const tip = useTooltip()
  const max = Math.max(1e-9, ...values.flat())
  const padL = 44, padT = 18
  const cell = Math.max(14, Math.min(48, (width - padL) / Math.max(1, cols.length)))
  const rowH = Math.min(26, cell)
  const height = padT + rowH * rows.length + 4
  const level = (v: number) => (v <= 0 ? 0 : Math.min(7, 1 + Math.floor((v / max) * 6.999)))
  return (
    <div ref={ref}>
      <svg className="chart" width={width} height={height} role="img" aria-label={label}>
        {cols.map((c, i) => (
          <text key={c} x={padL + i * cell + cell / 2} y={12} textAnchor="middle">{c}</text>
        ))}
        {rows.map((r, ri) => (
          <g key={r}>
            <text x={padL - 6} y={padT + ri * rowH + rowH / 2 + 4} textAnchor="end">{r}</text>
            {cols.map((c, ci) => {
              const v = values[ri]?.[ci] ?? 0
              return (
                <rect
                  key={c} x={padL + ci * cell + 1} y={padT + ri * rowH + 1} width={cell - 2} height={rowH - 2} rx={3}
                  fill={`var(--seq-${level(v)})`}
                  onMouseMove={(e) => tip.show(e, <div><strong>{r} · {c}</strong><div>{fmt(v)}</div>{caption && <div>{caption(ri)}</div>}</div>)}
                  onMouseLeave={tip.hide}
                />
              )
            })}
          </g>
        ))}
      </svg>
      <div className="legend">
        <span>Less</span>
        {[1, 2, 3, 4, 5, 6, 7].map((l) => <span key={l} className="swatch" style={{ background: `var(--seq-${l})`, marginRight: 0 }} />)}
        <span>More</span>
      </div>
      <TableView head={['', ...cols]} rows={rows.map((r, ri) => [r, ...cols.map((_, ci) => fmt(values[ri]?.[ci] ?? 0))])} />
      {tip.node}
    </div>
  )
}
