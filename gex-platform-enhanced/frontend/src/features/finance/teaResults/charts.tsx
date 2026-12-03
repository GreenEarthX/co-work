// Charts of the TEA results screen: plain SVG in the GEX tokens (brand/gex_tokens.json data_roles). They draw
// the stored figures they are given; they compute nothing but positions.
import { ROLE } from '@/lib/houseStyle'

const OUT = ROLE.outflow          // cost and outflow
const IN = ROLE.inflow            // revenue and inflow
const RES = ROLE.result           // a result (a total)
const OUT_SOFT = '#e3b58f'        // a secondary cost part (tint of the outflow role)
const GRID = '#e2e8f0'
const AXIS = '#94a3b8'
const TXT = '#334155'
const MUTED = '#64748b'
const FONT = { fontFamily: '"Inria Sans", system-ui, sans-serif', fontSize: 12 } as const
const sign = (v: number) => (v > 0 ? '+' : v < 0 ? '−' : '')

const fmt = (v: number, d = 2) => v.toLocaleString('en-GB', { minimumFractionDigits: d, maximumFractionDigits: d })

/** Decimals a tick needs so that neighbouring ticks never print the same. */
const tickDigits = (t: number[]) => { const st = t.length > 1 ? Math.abs(t[1] - t[0]) : 1; return st >= 1 ? 0 : st >= 0.1 ? 1 : 2 }

function ticks(lo: number, hi: number, n = 5): number[] {
  const span = hi - lo || 1
  const step0 = span / n
  const mag = 10 ** Math.floor(Math.log10(step0))
  const step = [1, 2, 2.5, 5, 10].map(k => k * mag).find(s => s >= step0) ?? step0
  const out = []
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(+v.toFixed(10))
  return out
}

export function Legend({ items }: { items: { label: string; color?: string; dashed?: boolean; line?: boolean }[] }) {
  return (
    <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-slate-600">
      {items.map(i => (
        <span key={i.label} className="inline-flex items-center gap-1.5">
          {i.line ? <span className="inline-block w-4 border-t-2" style={{ borderColor: i.color ?? RES, borderStyle: i.dashed ? 'dashed' : 'solid' }} />
            : <span className="inline-block h-2.5 w-2.5" style={i.dashed ? { border: `1px dashed ${MUTED}` } : { background: i.color }} />}
          {i.label}
        </span>))}
    </div>
  )
}

/** A build-up: each part stacks on the last; the total is drawn from zero. `missing` parts are dashed and empty. */
export function Waterfall({ parts, total, unit, refLine, missing = [], height = 280, testId, w = 620 }: {
  parts: { label: string; value: number; tone?: 'cost' | 'soft' | 'credit' }[]; total: { label: string; value: number }
  unit: string; refLine?: { value: number; label: string } | null; missing?: string[]; height?: number; testId?: string; w?: number
}) {
  const W = w, L = 48, R = 12, T = 24, B = 44
  let run = 0
  const bars = parts.map(p => { const from = run; run += p.value; return { ...p, from, to: run } })
  const all = [0, total.value, ...bars.flatMap(b => [b.from, b.to]), ...(refLine ? [refLine.value] : [])]
  const lo = Math.min(0, ...all), hi = Math.max(...all) * 1.08 || 1
  const y = (v: number) => T + (height - T - B) * (1 - (v - lo) / (hi - lo))
  const cols = bars.length + missing.length + 1
  const cw = (W - L - R) / cols, bw = Math.min(90, cw * 0.62)
  const x = (i: number) => L + cw * i + (cw - bw) / 2
  return (
    <svg viewBox={`0 0 ${W} ${height}`} width="100%" style={{ ...FONT, maxWidth: W }} role="img" aria-label={`${total.label} build-up, ${unit}`} data-testid={testId}>
      <text x={4} y={12} fill={TXT} fontWeight={600}>{unit}</text>
      {(() => { const tk = ticks(lo, hi); const d = tickDigits(tk); return tk.map(t => <g key={t}><line x1={L} x2={W - R} y1={y(t)} y2={y(t)} stroke={GRID} />
        <text x={L - 6} y={y(t) + 4} textAnchor="end" fill={MUTED}>{fmt(t, d)}</text></g>) })()}
      <line x1={L} x2={W - R} y1={y(0)} y2={y(0)} stroke={AXIS} />
      {bars.map((b, i) => {
        const top = y(Math.max(b.from, b.to)), h = Math.max(1, Math.abs(y(b.from) - y(b.to)))
        const color = b.tone === 'credit' ? IN : b.tone === 'soft' ? OUT_SOFT : OUT
        return <g key={b.label}>
          <rect x={x(i)} y={top} width={bw} height={h} fill={color} />
          <text x={x(i) + bw / 2} y={top - 5} textAnchor="middle" fill={TXT} fontWeight={600}>{sign(b.value)}{fmt(Math.abs(b.value))}</text>
          <foreignObject x={x(i) - 10} y={height - B + 4} width={bw + 20} height={B - 4}>
            <div style={{ ...FONT, color: MUTED, textAlign: 'center', lineHeight: '12px' }}>{b.label}</div></foreignObject>
        </g>
      })}
      {missing.map((m, j) => {
        const i = bars.length + j
        return <g key={m}><rect x={x(i)} y={y(run) - 14} width={bw} height={14} fill="none" stroke={MUTED} strokeDasharray="3 2" />
          <text x={x(i) + bw / 2} y={y(run) - 18} textAnchor="middle" fill={MUTED}>not entered</text>
          <foreignObject x={x(i) - 10} y={height - B + 4} width={bw + 20} height={B - 4}>
            <div style={{ ...FONT, color: MUTED, textAlign: 'center', lineHeight: '12px' }}>{m}</div></foreignObject></g>
      })}
      {(() => { const i = cols - 1; const top = y(Math.max(0, total.value)); const h = Math.abs(y(0) - y(total.value))
        return <g><rect x={x(i)} y={top} width={bw} height={Math.max(1, h)} fill={RES} />
          <text x={x(i) + bw / 2} y={top - 5} textAnchor="middle" fill={TXT} fontWeight={700}>{fmt(total.value)}</text>
          <foreignObject x={x(i) - 10} y={height - B + 4} width={bw + 20} height={B - 4}>
            <div style={{ ...FONT, color: MUTED, textAlign: 'center', lineHeight: '12px' }}>{total.label}</div></foreignObject></g> })()}
      {refLine && <g><line x1={L} x2={W - R} y1={y(refLine.value)} y2={y(refLine.value)} stroke={RES} strokeDasharray="5 4" />
        <rect x={W - R - 8 - refLine.label.length * 6.4} y={y(refLine.value) - 19} width={refLine.label.length * 6.4 + 8} height={15} fill="white" opacity={0.9} />
        <text x={W - R - 4} y={y(refLine.value) - 7} textAnchor="end" fill={RES} fontWeight={600}>{refLine.label}</text></g>}
    </svg>
  )
}

/** Horizontal bars, largest first as given. `split` draws two parts (e.g. purchased and installation). */
export function HBars({ rows, unit, color = OUT, testId, w = 620 }: {
  rows: { label: string; value: number; split?: number }[]; unit: string; color?: string; testId?: string; w?: number
}) {
  const W = w, L = Math.min(230, w * 0.32), R = 70, rowH = 26, T = 6
  const H = T + rows.length * rowH + 44
  const max = Math.max(...rows.map(r => r.value), 0) || 1
  const x = (v: number) => L + (W - L - R) * (v / max)
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" style={{ ...FONT, maxWidth: W }} role="img" aria-label={unit} data-testid={testId}>
      {(() => { const tk = ticks(0, max, 4); const d = tickDigits(tk); return tk.map(t => <g key={t}><line x1={x(t)} x2={x(t)} y1={T} y2={H - 38} stroke={GRID} />
        <text x={x(t)} y={H - 22} textAnchor="middle" fill={MUTED}>{fmt(t, d)}</text></g>) })()}
      <line x1={L} x2={L} y1={T} y2={H - 38} stroke={AXIS} />
      {rows.map((r, i) => {
        const yy = T + i * rowH + 4
        return <g key={r.label}>
          <text x={L - 8} y={yy + 12} textAnchor="end" fill={TXT}>{r.label}</text>
          {r.split != null ? <>
            <rect x={L} y={yy} width={x(r.split) - L} height={16} fill={color} />
            <rect x={x(r.split)} y={yy} width={x(r.value) - x(r.split)} height={16} fill={OUT_SOFT} /></>
            : <rect x={L} y={yy} width={Math.max(1, x(r.value) - L)} height={16} fill={color} />}
          <text x={x(r.value) + 6} y={yy + 12} fill={TXT} fontWeight={600}>{fmt(r.value, max < 1 ? 3 : 2)}</text>
        </g>
      })}
      <text x={(L + W - R) / 2} y={H - 3} textAnchor="middle" fill={MUTED}>{unit}</text>
    </svg>
  )
}

/** Annual net cash flow (bars) and the cumulative position (line), with the phases bracketed above. */
export function CashFlowChart({ periods, flows, cumulative, phases, unit, testId, lowest, positiveAt, w = 1240 }: {
  periods: number[]; flows: number[]; cumulative: number[]; unit: string; testId?: string
  phases: { label: string; from: number; to: number }[]; lowest?: { value: number; period: number } | null
  positiveAt?: number | null; w?: number
}) {
  const W = w, L = 56, R = 16, T = 46, B = 34, H = 360
  const vals = [...flows, ...cumulative, 0].map(v => v / 1e6)
  const lo = Math.min(...vals) * 1.1, hi = Math.max(...vals, 0) * 1.15 || 1
  const n = periods.length, cw = (W - L - R) / Math.max(1, n), bw = Math.max(3, cw * 0.6)
  const xi = (i: number) => L + cw * i + cw / 2
  const y = (v: number) => T + (H - T - B) * (1 - (v - lo) / (hi - lo))
  const idx = (p: number) => periods.indexOf(p)
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" style={{ ...FONT, maxWidth: W }} role="img" aria-label={`Net cash flow and cumulative cash, ${unit}`} data-testid={testId}>
      <text x={4} y={T - 8} fill={TXT} fontWeight={600}>{unit}</text>
      {phases.map((ph, k) => { const a = idx(ph.from), b = idx(ph.to); if (a < 0 || b < 0) return null
        const x1 = L + cw * a + 2, x2 = L + cw * (b + 1) - 2, yy = 10 + (k % 2) * 14
        return <g key={ph.label + k}><path d={`M${x1},${yy + 6} V${yy} H${x2} V${yy + 6}`} fill="none" stroke={AXIS} />
          <text x={(x1 + x2) / 2} y={yy - 2} textAnchor="middle" fill={MUTED}>{ph.label}</text></g> })}
      {(() => { const tk = ticks(lo, hi); const d = tickDigits(tk); return tk.map(t => <g key={t}><line x1={L} x2={W - R} y1={y(t)} y2={y(t)} stroke={GRID} />
        <text x={L - 6} y={y(t) + 4} textAnchor="end" fill={MUTED}>{fmt(t, d).replace(/^-/, '−')}</text></g>) })()}
      <line x1={L} x2={W - R} y1={y(0)} y2={y(0)} stroke={AXIS} />
      {flows.map((f, i) => { const v = f / 1e6; const top = y(Math.max(0, v)); const h = Math.max(1, Math.abs(y(0) - y(v)))
        return <rect key={i} x={xi(i) - bw / 2} y={top} width={bw} height={h} fill={v < 0 ? OUT : IN} /> })}
      <polyline fill="none" stroke={RES} strokeWidth={1.6} points={cumulative.map((c, i) => `${xi(i)},${y(c / 1e6)}`).join(' ')} />
      {lowest && idx(lowest.period) >= 0 && <g><circle cx={xi(idx(lowest.period))} cy={y(-lowest.value / 1e6)} r={3.5} fill={RES} />
        <text x={xi(idx(lowest.period)) + 8} y={y(-lowest.value / 1e6) + 14} fill={TXT} fontWeight={600}>
          Lowest cumulative cash {fmt(-lowest.value / 1e6)} (year {lowest.period})</text></g>}
      {positiveAt != null && <text x={W - R} y={T + 4} textAnchor="end" fill={TXT} fontWeight={600}>Cumulative turns positive at {fmt(positiveAt, 1)} years</text>}
      {periods.map((p, i) => (n <= 30 || i % 2 === 0) && <text key={p} x={xi(i)} y={H - B + 16} textAnchor="middle" fill={MUTED}>{p}</text>)}
      <text x={W - R} y={H - 2} textAnchor="end" fill={TXT}>Project year (0 = FID)</text>
    </svg>
  )
}

/** Effect of each input on a result: low and high input around the base. */
export function Tornado({ rows, base, unit, testId, w = 1240 }: {
  rows: { label: string; low: number; high: number }[]; base: number; unit: string; testId?: string; w?: number
}) {
  const W = w, L = Math.min(330, w * 0.36), R = 60, rowH = 28, T = 22
  const H = T + rows.length * rowH + 34
  const vals = rows.flatMap(r => [r.low, r.high]).concat(base)
  const pad = (Math.max(...vals) - Math.min(...vals)) * 0.08 || 1
  const lo = Math.min(...vals) - pad, hi = Math.max(...vals) + pad
  const x = (v: number) => L + (W - L - R) * ((v - lo) / (hi - lo))
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" style={{ ...FONT, maxWidth: W }} role="img" aria-label={`Effect of each input, ${unit}`} data-testid={testId}>
      <text x={x(base)} y={12} textAnchor="middle" fill={TXT} fontWeight={600}>Base {fmt(base)}</text>
      {ticks(lo, hi).map(t => <g key={t}><line x1={x(t)} x2={x(t)} y1={T} y2={H - 28} stroke={GRID} />
        <text x={x(t)} y={H - 14} textAnchor="middle" fill={MUTED}>{fmt(t)}</text></g>)}
      {rows.map((r, i) => { const yy = T + i * rowH + 4
        const a = Math.min(r.low, r.high), b = Math.max(r.low, r.high)
        return <g key={r.label}>
          <text x={L - 8} y={yy + 12} textAnchor="end" fill={TXT}>{r.label}</text>
          <rect x={x(Math.min(a, base))} y={yy} width={Math.abs(x(base) - x(a))} height={16} fill="#64748b" />
          <rect x={x(base)} y={yy} width={Math.max(0, x(b) - x(base))} height={16} fill="#cbd5e1" />
          <text x={x(a) - 4} y={yy + 12} textAnchor="end" fill={MUTED}>{fmt(a)}</text>
          <text x={x(b) + 4} y={yy + 12} fill={MUTED}>{fmt(b)}</text>
        </g> })}
      <line x1={x(base)} x2={x(base)} y1={T - 2} y2={H - 28} stroke={RES} strokeWidth={1.5} />
      <text x={(L + W - R) / 2} y={H} textAnchor="middle" fill={MUTED}>{unit}</text>
    </svg>
  )
}

export interface Flow { label: string; detail: string; internal?: boolean }
/** What crosses the plant boundary. An internal transfer is drawn dashed and labelled internal. */
export function BoundaryDiagram({ inputs, outputs, title, subtitle, testId, w = 1240 }: {
  inputs: Flow[]; outputs: Flow[]; title: string; subtitle: string; testId?: string; w?: number
}) {
  const W = w, rowH = 62, n = Math.max(inputs.length, outputs.length, 2), H = 40 + n * rowH
  const bw = 230, bx = (W - bw) / 2, by = 30, bh = H - 50
  const yAt = (i: number, k: number) => by + bh * ((i + 0.5) / k)
  const arrow = (x1: number, x2: number, y: number, color: string, dashed?: boolean) => (
    <g><line x1={x1} x2={x2 - 8} y1={y} y2={y} stroke={color} strokeWidth={2.5} strokeDasharray={dashed ? '6 4' : undefined} />
      <path d={`M${x2 - 10},${y - 5} L${x2},${y} L${x2 - 10},${y + 5} Z`} fill={color} /></g>)
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" style={{ ...FONT, maxWidth: W }} role="img" aria-label="System boundary" data-testid={testId}>
      <text x={bx + bw / 2} y={16} textAnchor="middle" fill={MUTED} letterSpacing="0.08em">SYSTEM BOUNDARY</text>
      <rect x={bx} y={by} width={bw} height={bh} fill="#f8fafc" stroke={TXT} strokeDasharray="5 3" />
      <text x={bx + bw / 2} y={by + bh / 2 - 4} textAnchor="middle" fill={RES} fontSize={13} fontWeight={700}>{title}</text>
      <text x={bx + bw / 2} y={by + bh / 2 + 14} textAnchor="middle" fill={MUTED}>{subtitle}</text>
      {inputs.map((f, i) => { const y = yAt(i, inputs.length); const c = f.internal ? MUTED : OUT
        return <g key={f.label}>
          <text x={bx - 130} y={y - 6} textAnchor="end" fill={TXT} fontWeight={600}>{f.label}{f.internal ? ' (internal)' : ''}</text>
          <text x={bx - 130} y={y + 10} textAnchor="end" fill={MUTED}>{f.detail}</text>
          {arrow(bx - 120, bx - 10, y, c, f.internal)}</g> })}
      {outputs.map((f, i) => { const y = yAt(i, outputs.length); const c = f.internal ? MUTED : IN
        return <g key={f.label}>
          {arrow(bx + bw + 10, bx + bw + 120, y, c, f.internal)}
          <text x={bx + bw + 130} y={y - 6} fill={TXT} fontWeight={600}>{f.label}{f.internal ? ' (internal)' : ''}</text>
          <text x={bx + bw + 130} y={y + 10} fill={MUTED}>{f.detail}</text></g> })}
    </svg>
  )
}
