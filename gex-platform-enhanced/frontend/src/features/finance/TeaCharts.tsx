// Screen part: the three graphs of a TEA run's results view (JML, 21 Nov 2026).
/**
 * Drawn from the run's record only (tea_inputs.analysis), like every table beside them:
 *   1. CostPerKgBar       where the required price comes from (parts of a whole, one stacked bar)
 *   2. CostByYearChart    what the plant costs each year, by component (stacked columns, M EUR)
 *   3. GabillonPriceChart the product's Gabillon price by operating year against the required price
 *   4. IndexChart         the cost index, published and approved forward, cost base and COD marked
 *   5. CashFlowChart      a returns version's annual cash flow: flows and cumulative, two panels
 * Plain SVG, no chart library: deterministic, printable, testable. House style: slate inks, one
 * accent for the figure that matters (the required price), units on every axis, no gridline noise.
 */
import { LEGACY_CURRENCY } from '@/lib/money'
import { nf } from '@/lib/houseStyle'

/* eslint-disable @typescript-eslint/no-explicit-any */
const INK = '#0f172a', MUTED = '#64748b', RULE = '#cbd5e1', ACCENT = '#b45309'
const SHADES = ['#1e293b', '#475569', '#64748b', '#94a3b8', '#cbd5e1', '#e2e8f0']
// Muted category colours with matching label contrast.
const COST_COLOURS = [
  { fill: '#334e68', text: '#ffffff' },
  { fill: '#9b7543', text: '#ffffff' },
  { fill: '#729bb2', text: '#0f172a' },
  { fill: '#6b9d98', text: '#0f172a' },
  { fill: '#b9b0cb', text: '#0f172a' },
  { fill: '#c9bda8', text: '#0f172a' },
]
const FONT = { fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace', fontSize: 10 }

function niceMax(v: number): number {
  if (v <= 0) return 1
  const p = 10 ** Math.floor(Math.log10(v)), r = v / p
  return (r <= 1 ? 1 : r <= 2 ? 2 : r <= 2.5 ? 2.5 : r <= 5 ? 5 : 10) * p
}

/** 1 — the required price split into its parts, which add back to it. */
export function CostPerKgBar({ pk, ccy }: { pk: any; ccy: string }) {
  const parts: [string, number][] = [
    ['Capital', pk.capital],
    ...Object.entries(pk.variable as Record<string, number>).map(([k, v]) => [k, v] as [string, number]),
    ['Fixed operating', Object.values(pk.fixed as Record<string, number>).reduce((s, v) => s + v, 0)],
  ].filter(([, v]) => v > 0) as [string, number][]
  const total = parts.reduce((s, [, v]) => s + v, 0) || 1
  const W = 640, x0 = 8, bw = W - 16
  let x = x0
  return (
    <figure data-testid="chart-cost-per-kg" className="m-0" style={{ maxWidth: 760 }}>
      <svg viewBox={`0 0 ${W} 96`} width="100%" role="img" aria-label={`Required price ${nf(pk.levelized_cost, 3)} ${ccy}/kg by part`} style={FONT}>
        {parts.map(([k, v], i) => {
          const colour = COST_COLOURS[i % COST_COLOURS.length]
          const w = (v / total) * bw, cx = x + w / 2, seg = (
            <g key={k}>
              <rect x={x} y={8} width={Math.max(w - 1, 0)} height={28} fill={colour.fill} />
              {w > 44 && <text x={cx} y={26} textAnchor="middle" fill={colour.text}>{nf(v, 3)}</text>}
            </g>)
          x += w
          return seg
        })}
        {(() => { let lx = x0; return parts.map(([k, v], i) => {
          const el = <g key={`l-${k}`}><rect x={lx} y={50} width={9} height={9} fill={COST_COLOURS[i % COST_COLOURS.length].fill} />
            <text x={lx + 13} y={58} fill={INK}>{k} {nf(v / total * 100, 0)}%</text></g>
          lx += 13 + (k.length + 5) * 6.4 + 14
          return el
        }) })()}
        <text x={x0} y={84} fill={MUTED}>{ccy}/kg · parts of the required price {nf(pk.levelized_cost, 3)}; they add back to it</text>
      </svg>
    </figure>
  )
}

/** 2 — cost per year by component (constant cost-base money), construction years included. */
export function CostByYearChart({ years, ccy }: { years: any[]; ccy: string }) {
  const comps: [string, string, string][] = [['capital', 'Capital', SHADES[0]], ['fixed_opex', 'Fixed', SHADES[2]], ['variable_opex', 'Variable', SHADES[3]]]
  const stack = (y: any) => comps.reduce((s, [k]) => s + Math.max(y[k] ?? 0, 0), 0)
  const max = niceMax(Math.max(...years.map(stack), 1) / 1e6)
  const W = 640, H = 200, L = 44, R = 8, T = 10, B = 28, pw = W - L - R, ph = H - T - B
  const bw = pw / years.length, yv = (v: number) => T + ph - (v / max) * ph
  const ticks = [0, max / 2, max]
  const byProduct = years.some(y => (y.by_product_revenue ?? 0) > 0)
  return (
    <figure data-testid="chart-cost-by-year" className="m-0" style={{ maxWidth: 760 }}>
      <svg viewBox={`0 0 ${W} ${H + 20}`} width="100%" role="img" aria-label={`Cost by year, M ${ccy}`} style={FONT}>
        {ticks.map(t => <g key={t}><line x1={L} x2={W - R} y1={yv(t)} y2={yv(t)} stroke={RULE} strokeWidth={0.5} />
          <text x={L - 4} y={yv(t) + 3} textAnchor="end" fill={MUTED}>{nf(t, max < 10 ? 1 : 0)}</text></g>)}
        {years.map((y, i) => {
          let acc = 0
          return <g key={y.year}>{comps.map(([k, , c]) => {
            const v = Math.max(y[k] ?? 0, 0) / 1e6
            const r = <rect key={k} x={L + i * bw + bw * 0.15} y={yv(acc + v)} width={bw * 0.7} height={yv(acc) - yv(acc + v)} fill={c} />
            acc += v
            return r
          })}
            {(i % Math.ceil(years.length / 13) === 0) && <text x={L + i * bw + bw / 2} y={H - B + 12} textAnchor="middle" fill={MUTED}>{y.year}</text>}
          </g>
        })}
        <text x={L} y={H - 2} fill={MUTED}>year · M {ccy} per year, constant cost-base money{byProduct ? '; by-product revenue not drawn (in the table)' : ''}</text>
        {comps.map(([, label, c], i) => <g key={label}><rect x={W - R - 210 + i * 72} y={H + 6} width={9} height={9} fill={c} />
          <text x={W - R - 197 + i * 72} y={H + 14} fill={INK}>{label}</text></g>)}
      </svg>
    </figure>
  )
}

/** Right-hand labels at their line's height, pushed apart so none overlaps (12 units apart). */
function endLabels(items: [string, number, string][], x: number, top: number, bottom: number) {
  const sorted = [...items].sort((a, b) => a[1] - b[1]).map(([t, y, c]) => ({ t, y: y + 3, c }))
  for (let i = 1; i < sorted.length; i++) sorted[i].y = Math.max(sorted[i].y, sorted[i - 1].y + 12)
  const over = sorted.length ? sorted[sorted.length - 1].y - bottom : 0
  if (over > 0) sorted.forEach(l => { l.y = Math.max(l.y - over, top) })
  return sorted.map(l => <text key={l.t} x={x} y={l.y} fill={l.c}>{l.t}</text>)
}

/** 3 — the product's Gabillon price per operating year against the run's required price. */
export function GabillonPriceChart({ mr }: { mr: any }) {
  const ys: any[] = mr.years ?? []
  if (!ys.length) return null
  const entered: number | null = mr.entered_price?.price ?? null
  const vals = [...ys.map(y => y.price_real), ...ys.map(y => y.price_nominal), mr.required_price, mr.levelised_price,
    ...(entered != null ? [entered] : [])]
  const max = niceMax(Math.max(...vals))
  const W = 640, H = 200, L = 44, R = 150, T = 10, B = 28, pw = W - L - R, ph = H - T - B
  const xv = (i: number) => L + (ys.length === 1 ? pw / 2 : (i / (ys.length - 1)) * pw)
  const yv = (v: number) => T + ph - (v / max) * ph
  const line = (k: string) => ys.map((y, i) => `${i ? 'L' : 'M'}${xv(i)} ${yv(y[k])}`).join('')
  const ticks = [0, max / 2, max]
  const last = ys[ys.length - 1]
  return (
    <figure data-testid="chart-gabillon" className="m-0" style={{ maxWidth: 760 }}>
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label={`Gabillon price against the required price, ${mr.unit}`} style={FONT}>
        {ticks.map(t => <g key={t}><line x1={L} x2={L + pw} y1={yv(t)} y2={yv(t)} stroke={RULE} strokeWidth={0.5} />
          <text x={L - 4} y={yv(t) + 3} textAnchor="end" fill={MUTED}>{nf(t, 2)}</text></g>)}
        <line x1={L} x2={L + pw} y1={yv(mr.required_price)} y2={yv(mr.required_price)} stroke={ACCENT} strokeWidth={1.5} />
        <path d={line('price_nominal')} fill="none" stroke={SHADES[3]} strokeWidth={1} />
        <path d={line('price_real')} fill="none" stroke={SHADES[0]} strokeWidth={1.5} />
        <line x1={L} x2={L + pw} y1={yv(mr.levelised_price)} y2={yv(mr.levelised_price)} stroke={SHADES[0]} strokeDasharray="4 3" strokeWidth={1} />
        {entered != null && <line data-testid="entered-price-line" x1={L} x2={L + pw} y1={yv(entered)} y2={yv(entered)} stroke="#2f6690" strokeDasharray="6 3" strokeWidth={1.25} />}
        {endLabels([
          [`Required ${nf(mr.required_price, 3)}`, yv(mr.required_price), ACCENT],
          [`Nominal ${nf(last.price_nominal, 3)}`, yv(last.price_nominal), MUTED],
          [`Real ${nf(last.price_real, 3)}`, yv(last.price_real), INK],
          [`Levelised ${nf(mr.levelised_price, 3)}`, yv(mr.levelised_price), INK],
          ...(entered != null ? [[`Entered ${nf(entered, 3)}`, yv(entered), '#2f6690'] as [string, number, string]] : []),
        ], L + pw + 6, T + 4, T + ph + 3)}
        {ys.map((y, i) => (i % Math.ceil(ys.length / 12) === 0) &&
          <text key={y.year} x={xv(i)} y={H - B + 12} textAnchor="middle" fill={MUTED}>{y.operating_year}</text>)}
        <text x={L} y={H - 2} fill={MUTED}>operating year · {mr.unit} · Gabillon {mr.molecule}, {mr.calibration_status}{mr.calibration_status === 'SEED' ? ' (expert priors, not a market quote)' : ''}</text>
      </svg>
    </figure>
  )
}

/** 4 — the cost index from the earliest price year to the cost base, and over construction when
 *  dated: published solid, approved forward dashed with its 90% band, cost base and COD marked. */
export function IndexChart({ esc }: { esc: any }) {
  const pts: { year: number; value: number; kind: string; low?: number; high?: number }[] = [
    ...(esc.series ?? []),
    ...((esc.construction?.years ?? []) as any[]).map(r => ({ year: r.calendar_year, ...r.index })),
  ].filter((p, i, all) => all.findIndex(q => q.year === p.year) === i).sort((a, b) => a.year - b.year)
  if (pts.length < 2) return null
  const y0 = pts[0].year, y1 = pts[pts.length - 1].year
  const vals = pts.flatMap(p => [p.value, p.low ?? p.value, p.high ?? p.value])
  const lo = Math.floor(Math.min(...vals) / 100) * 100, max = niceMax(Math.max(...vals))
  const W = 640, H = 200, L = 44, R = 90, T = 10, B = 28, pw = W - L - R, ph = H - T - B
  const xv = (y: number) => L + ((y - y0) / Math.max(y1 - y0, 1)) * pw
  const yv = (v: number) => T + ph - ((v - lo) / (max - lo)) * ph
  const pub = pts.filter(p => p.kind === 'PUBLISHED'), fwd = pts.filter(p => p.kind === 'FORWARD')
  const path = (ps: typeof pts) => ps.map((p, i) => `${i ? 'L' : 'M'}${xv(p.year)} ${yv(p.value)}`).join('')
  const lastPub = pub[pub.length - 1]
  const fwdLine = lastPub ? [lastPub, ...fwd] : fwd
  const band = fwd.filter(p => p.low != null && p.high != null)
  const bandPath = band.length ? `M${band.map(p => `${xv(p.year)} ${yv(p.high!)}`).join(' L')} L${[...band].reverse().map(p => `${xv(p.year)} ${yv(p.low!)}`).join(' L')} Z` : ''
  const base = esc.cost_base_year, cod = esc.construction?.cod_year
  const ticks = [lo, (lo + max) / 2, max]
  return (
    <figure data-testid="chart-index" className="m-0" style={{ maxWidth: 760 }}>
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label="Cost index by year: published and approved forward" style={FONT}>
        {ticks.map(t => <g key={t}><line x1={L} x2={L + pw} y1={yv(t)} y2={yv(t)} stroke={RULE} strokeWidth={0.5} />
          <text x={L - 4} y={yv(t) + 3} textAnchor="end" fill={MUTED}>{nf(t, 0)}</text></g>)}
        {bandPath && band.length > 1 && <path d={bandPath} fill={SHADES[4]} opacity={0.6} />}
        {band.map(p => <g key={`w-${p.year}`} data-testid="index-band-whisker">
          <line x1={xv(p.year)} x2={xv(p.year)} y1={yv(p.low!)} y2={yv(p.high!)} stroke={MUTED} strokeWidth={1} />
          <line x1={xv(p.year) - 4} x2={xv(p.year) + 4} y1={yv(p.low!)} y2={yv(p.low!)} stroke={MUTED} />
          <line x1={xv(p.year) - 4} x2={xv(p.year) + 4} y1={yv(p.high!)} y2={yv(p.high!)} stroke={MUTED} />
          <text x={xv(p.year) - 6} y={yv(p.high!) + 3} textAnchor="end" fill={MUTED}>95% {nf(p.high!, 0)}</text>
          <text x={xv(p.year) - 6} y={yv(p.low!) + 3} textAnchor="end" fill={MUTED}>5% {nf(p.low!, 0)}</text></g>)}
        <path d={path(pub)} fill="none" stroke={INK} strokeWidth={1.5} />
        {fwdLine.length > 1 && <path d={path(fwdLine)} fill="none" stroke={INK} strokeWidth={1.5} strokeDasharray="4 3" />}
        {[[base, 'cost base'], [cod, 'COD']].filter(([y]) => y != null && y >= y0 && y <= y1).map(([y, t]) => (
          <g key={String(t)}><line x1={xv(y as number)} x2={xv(y as number)} y1={T} y2={T + ph} stroke={ACCENT} strokeWidth={1} />
            <text x={xv(y as number) + 3} y={T + 9} fill={ACCENT}>{t} {y}</text></g>))}
        {pts.filter((_, i) => i % Math.ceil(pts.length / 10) === 0 || _.year === y1).map(p =>
          <text key={p.year} x={xv(p.year)} y={H - B + 12} textAnchor="middle" fill={MUTED}>{p.year}</text>)}
        <text x={L + pw + 6} y={yv(pts[pts.length - 1].value) + 3} fill={INK}>{nf(pts[pts.length - 1].value, 1)}</text>
        <text x={L} y={H - 2} fill={MUTED}>year · CEPCI · published solid; approved GEX index forward dashed, its 90% band as a bar (shaded over several years)</text>
      </svg>
    </figure>
  )
}

/** 5 — a returns version's annual cash flow: two aligned panels with their own scales, periodic
 *  flows (inflow / outflow) and the cumulative position. Never a dual axis. Annual only. */
export function CashFlowChart({ flows, label, ccy = LEGACY_CURRENCY }: { flows: number[]; label: string; ccy?: string }) {
  if (!flows?.length) return null
  const m = flows.map(v => v / 1e6)
  const cum = m.reduce<number[]>((a, v) => [...a, (a.length ? a[a.length - 1] : 0) + v], [])
  const W = 640, L = 52, R = 8, pw = W - L - R, bw = pw / m.length, ph = 110
  const panel = (vals: number[], top: number, bars: boolean) => {
    const hi = Math.max(...vals, 0), lo = Math.min(...vals, 0)
    const span = (hi - lo) || 1
    const yv = (v: number) => top + ((hi - v) / span) * ph
    return (
      <g>
        <line x1={L} x2={L + pw} y1={yv(0)} y2={yv(0)} stroke={MUTED} strokeWidth={0.75} />
        {[hi, lo].filter(v => v !== 0).map(v => <g key={v}><line x1={L} x2={L + pw} y1={yv(v)} y2={yv(v)} stroke={RULE} strokeWidth={0.5} />
          <text x={L - 4} y={yv(v) + 3} textAnchor="end" fill={MUTED}>{v < 0 ? `(${nf(-v, 0)})` : nf(v, 0)}</text></g>)}
        {bars ? vals.map((v, i) => <rect key={i} x={L + i * bw + bw * 0.15} width={bw * 0.7} y={Math.min(yv(v), yv(0))}
          height={Math.abs(yv(v) - yv(0))} fill={v < 0 ? '#b5651d' : '#2f6690'} />)
          : <path d={vals.map((v, i) => `${i ? 'L' : 'M'}${L + i * bw + bw / 2} ${yv(v)}`).join('')} fill="none" stroke={INK} strokeWidth={1.5} />}
      </g>)
  }
  return (
    <figure data-testid="chart-cash-flow" className="m-0" style={{ maxWidth: 760 }}>
      <svg viewBox={`0 0 ${W} ${2 * ph + 64}`} width="100%" role="img" aria-label={`${label}, annual, M ${ccy}`} style={FONT}>
        <text x={L} y={10} fill={INK}>{label} per year, M {ccy}</text>
        {panel(m, 16, true)}
        <text x={L} y={ph + 34} fill={INK}>Cumulative, M {ccy}</text>
        {panel(cum, ph + 40, false)}
        {m.map((_, i) => (i % Math.ceil(m.length / 13) === 0) && <text key={i} x={L + i * bw + bw / 2} y={2 * ph + 54} textAnchor="middle" fill={MUTED}>{i}</text>)}
        <rect x={W - R - 160} y={2} width={9} height={9} fill="#2f6690" /><text x={W - R - 147} y={10} fill={INK}>inflow</text>
        <rect x={W - R - 100} y={2} width={9} height={9} fill="#b5651d" /><text x={W - R - 87} y={10} fill={INK}>outflow</text>
      </svg>
    </figure>
  )
}
