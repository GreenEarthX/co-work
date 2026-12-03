// The tabs of the TEA results screen (Phase 2 brief §2.2). Every figure is read from the results object
// (./api.ts); what no engine computes is said to be so, never filled in.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useState } from 'react'
import { BoundaryDiagram, CashFlowChart, HBars, Legend, Tornado, Waterfall, type Flow } from './charts'
import { analysis, breakdown, results, sum, type TeaResults } from './api'
import { ROLE } from '@/lib/houseStyle'

const n = (v: number | null | undefined, d = 2) =>
  v == null || !Number.isFinite(Number(v)) ? '—' : Number(v).toLocaleString('en-GB', { minimumFractionDigits: d, maximumFractionDigits: d })
export const M = (v: number | null | undefined, d = 2) => (v == null ? '—' : n(Number(v) / 1e6, d).replace(/^-/, '−'))
const pctTxt = (v: number | null | undefined, d = 1) => (v == null ? '—' : `${n(Number(v) * 100, d)} %`)
const words = (s: string) => s.replace(/_/g, ' ').replace(/^./, c => c.toUpperCase())
/** An input value as the run states it, in a readable scale (large amounts in millions). */
const inputVal = (v: number | null | undefined) =>
  v == null ? '—' : Math.abs(Number(v)) >= 1e5 ? `${n(Number(v) / 1e6, 2)} M` : Math.abs(Number(v)) < 1 ? n(v, 4) : n(v, 2)

export function Panel({ title, note, children, testId }: { title: string; note?: string; children: React.ReactNode; testId?: string }) {
  return (
    <section className="space-y-2" data-testid={testId}>
      <div className="flex items-baseline justify-between border-b border-slate-200 pb-1">
        <h3 className="text-[13px] font-semibold text-slate-900">{title}</h3>
        {note && <span className="text-[11px] text-slate-500">{note}</span>}
      </div>
      {children}
    </section>
  )
}

export function NotComputed({ what, why }: { what: string; why?: string }) {
  return (
    <div className="rounded border border-dashed border-slate-300 px-3 py-2 text-[12px] text-slate-600" data-testid="not-computed">
      <span className="font-semibold">{what}: Not computed by this run.</span>{why ? ` ${why}` : ''}
    </div>
  )
}

export function Rows({ rows, testId }: { rows: [string, React.ReactNode, React.ReactNode?][]; testId?: string }) {
  return (
    <table className="w-full text-[12px]" data-testid={testId}><tbody>
      {rows.map(([k, v, s]) => (
        <tr key={k} className="border-b border-slate-100">
          <td className="py-1.5 pr-3 text-slate-700">{k}</td>
          <td className="py-1.5 text-right font-mono tabular-nums font-semibold text-slate-900">{v}</td>
          <td className="py-1.5 pl-2 text-right text-[11px] text-slate-500">{s ?? ''}</td>
        </tr>))}
    </tbody></table>
  )
}

/** The rows the cost per kg is made of, as the TEA run stored them (per_kg). */
export function costParts(r: TeaResults) {
  const pk = breakdown(r).per_kg ?? {}
  const parts = [
    { label: 'Capital', value: Number(pk.capital ?? 0) },
    { label: 'Fixed operating', value: sum(pk.fixed) },
    { label: 'Variable operating', value: sum(pk.variable) },
  ]
  const credit = Number(pk.by_product_credit ?? 0)
  return { parts: credit > 0 ? [...parts, { label: 'By-product sales', value: -credit, tone: 'credit' as const }] : parts,
           total: Number(pk.levelized_cost ?? r.run?.lcop), credit }
}

/** The year of the stored schedule with the highest output (a selection, not a calculation). */
export function fullYear(r: TeaResults): any | null {
  const s: any[] = results(r).schedule ?? []
  return s.length ? s.reduce((a, b) => (Number(b.output ?? 0) > Number(a.output ?? 0) ? b : a)) : null
}

export function tornadoRows(r: TeaResults) {
  const t: any[] = analysis(r).sensitivity?.tornado ?? []
  return [...t].sort((a, b) => Math.abs(b.high_lcop - b.low_lcop) - Math.abs(a.high_lcop - a.low_lcop))
}

// ── Summary ────────────────────────────────────────────────────────────────────────────────────────────────────
export function SummaryTab({ r }: { r: TeaResults }) {
  const ccy = r.currency
  const bd = breakdown(r), res = results(r), cap = bd.capital_costs ?? {}, cp = res.cash_profile
  const { parts, total, credit } = costParts(r)
  const fy = fullYear(r)
  const top = tornadoRows(r).slice(0, 5)
  const production = Math.max(0, ...((bd.years ?? []) as any[]).map(y => Number(y.production_kg ?? 0)))
  return (
    <div className="grid gap-8 lg:grid-cols-2">
      <Panel title="Levelised cost build-up" note={`${ccy} per kg, pre-tax, unfinanced`} testId="lcop-build-up">
        <Waterfall parts={parts} total={{ label: 'Levelised cost', value: total }} unit={`${ccy}/kg`}
          refLine={r.reference_price ? { value: r.reference_price.value, label: `${words(r.reference_price.kind)} ${n(r.reference_price.value)}` } : null} />
        <Legend items={[{ label: 'Cost', color: ROLE.outflow }, ...(credit > 0 ? [{ label: 'By-product sales (deducted)', color: ROLE.inflow }] : []),
          { label: 'Levelised cost', color: ROLE.result }, ...(r.reference_price ? [{ label: r.reference_price.source, line: true, dashed: true }] : [])]} />
        {credit === 0 && <p className="text-[11px] text-slate-500">No by-product revenue is deducted: no buyer is recorded for any by-product (no oxygen credit).</p>}
      </Panel>
      <Panel title="Key figures" note={`M ${ccy} unless stated`} testId="key-figures">
        <Rows rows={[
          ['Fixed capital', M(cap.fixed_capital), 'TEA run'],
          ['Working capital', M(cap.working_capital), 'TEA run, returned in the last year'],
          ['Interest during construction', r.version ? M(res.idc_eur) : '—', r.version ? 'financing case' : 'no returns version'],
          ['Total investment (FCI + pre-FID spend)', r.version ? M(res.total_investment_eur) : '—', r.version ? 'PF engine' : ''],
          ['Peak cumulative cash requirement', cp?.peak_requirement ? M(cp.peak_requirement.value) : 'Not computed',
            cp?.peak_requirement ? `year ${cp.peak_requirement.period}` : 'by this version'],
          ['Revenue, highest-output year', fy ? M(fy.revenue) : '—', fy ? `year ${fy.year}` : ''],
          ['Operating cost, highest-output year', fy ? M(fy.opex) : '—', fy ? `year ${fy.year}` : ''],
          ['EBITDA, highest-output year', fy ? M(fy.ebitda) : '—', fy ? `year ${fy.year}` : ''],
          ['Product output, highest year', n(production / 1000, 1), 't per year'],
        ]} />
        <p className="text-[11px] text-slate-500">Revenue: {r.revenue_standing.label}.</p>
      </Panel>
      <Panel title="What moves the levelised cost" note="the five largest, each input moved on its own" testId="what-moves">
        <Rows rows={top.map(t => [t.label, `${n(Math.min(t.low_lcop, t.high_lcop))} to ${n(Math.max(t.low_lcop, t.high_lcop))}`, `${ccy}/kg`])} />
        <p className="text-[11px] text-slate-500">Ranges as the TEA engine ran them (each stated on the Sensitivity tab); not all are ±20 %.</p>
      </Panel>
      <Panel title="Open items" note="affect the figures above" testId="open-items">
        {r.open_items.length === 0 ? <p className="text-[12px] text-slate-600">None recorded.</p> : (
          <ul className="space-y-1.5 rounded border-l-4 border-amber-600 bg-amber-50 px-4 py-3 text-[12px] text-slate-800">
            {r.open_items.map((o, i) => <li key={i}>{o.text}</li>)}
          </ul>)}
      </Panel>
    </div>
  )
}

// ── Capital and funding ────────────────────────────────────────────────────────────────────────────────────────
export function CapitalTab({ r }: { r: TeaResults }) {
  const ccy = r.currency, cap = breakdown(r).capital_costs ?? {}, res = results(r)
  const lines = r.cost_basis?.lines ?? []
  return (
    <div className="space-y-8">
      <Panel title="Fixed capital build-up" note={`M ${ccy}`} testId="fixed-capital">
        <Waterfall w={1240} height={300} unit={`M ${ccy}`} total={{ label: 'Fixed capital', value: Number(cap.fixed_capital ?? 0) / 1e6 }}
          parts={[['ISBL', cap.isbl], ['OSBL', cap.osbl], ['Design & engineering', cap.design_and_engineering], ['Contingency', cap.contingency]]
            .map(([l, v]) => ({ label: String(l), value: Number(v ?? 0) / 1e6 }))} />
        <p className="text-[11px] text-slate-500">OSBL, design &amp; engineering and contingency are 0 where the cost basis lines already carry them (stated in the run's defaults and bases).</p>
      </Panel>
      <Panel title="Funding requirement" note={`M ${ccy}`} testId="funding">
        {r.version ? <>
          <Waterfall w={1240} height={300} unit={`M ${ccy}`} total={{ label: 'Total investment', value: Number(res.total_investment_eur ?? 0) / 1e6 }}
            parts={[{ label: 'Fixed capital (FCI)', value: Number(res.fci_eur ?? 0) / 1e6 },
                    { label: 'Pre-FID spend (DEVEX)', value: Number(res.devex_eur ?? 0) / 1e6, tone: 'soft' }]}
            missing={['Land', 'Insurance in construction', 'Financing fees', "Owner's costs"]} />
          <Legend items={[{ label: 'Fixed capital', color: ROLE.outflow }, { label: 'Other funding items', color: '#e3b58f' },
            { label: 'Total investment (PF engine)', color: ROLE.result }, { label: 'Not entered', dashed: true }]} />
          <Rows rows={[['Interest during construction', M(res.idc_eur), 'financed in the debt; outside the total'],
                       ['Working capital', M(breakdown(r).capital_costs?.working_capital), 'TEA run; not in the returns case']]} />
          <p className="text-[11px] text-slate-500">The total is incomplete: land, insurance in construction, financing fees and owner's costs are not entered on the financing case.</p>
        </> : <NotComputed what="Funding requirement" why={r.version_note ?? undefined} />}
      </Panel>
      <Panel title="Cost per equipment line" note={`M ${ccy}, each with its cost source and status`} testId="equipment">
        {r.cost_basis ? (
          <table className="w-full text-[12px]">
            <thead><tr className="border-b border-slate-400 text-left text-[10px] uppercase tracking-wide text-slate-500">
              <th className="py-1">Line</th><th>Description</th><th className="text-right">Installed, M {ccy}</th><th className="pl-3">Price year</th><th>Status</th><th>Source</th></tr></thead>
            <tbody>{lines.map(l => (
              <tr key={l.line_ref} className="border-b border-slate-100 align-top">
                <td className="py-1 font-mono">{l.line_ref}</td><td className="pr-2">{l.description}</td>
                <td className="text-right font-mono tabular-nums">{M(l.installed_cost_eur)}</td>
                <td className="pl-3">{l.price_year ?? '—'}</td>
                <td className="pr-2 font-semibold text-amber-800">{l.status_label}</td>
                <td className="text-[11px] text-slate-500">{l.source}</td></tr>))}</tbody>
          </table>) : <NotComputed what="Equipment lines" why="The cost basis is the owner's record; this reader sees the run the shared version cites." />}
      </Panel>
      <Panel title="Shared infrastructure allocation" note="parent and subproject">
        <NotComputed what="Allocation" why={r.not_computed.shared_infrastructure_allocation} />
      </Panel>
    </div>
  )
}

// ── Operating cost and revenue ─────────────────────────────────────────────────────────────────────────────────
const STREAM = (s: string) => ({ co2: 'CO₂', h2: 'Hydrogen', hydrogen: 'Hydrogen', water: 'Process water', electricity: 'Electricity' } as Record<string, string>)[s] ?? words(s)

export function boundaryFlows(r: TeaResults): { inputs: Flow[]; outputs: Flow[]; title: string; subtitle: string } {
  const ccy = r.currency, req = r.run?.tea_inputs?.request ?? {}, q = req.quote_plant ?? {}, bd = breakdown(r)
  const inputs: Flow[] = Object.entries(q.variable_opex ?? {}).map(([k, v]: [string, any]) => ({
    label: STREAM(k), detail: `${n(v.consumption, 1)} ${v.unit} · ${Number(v.price) > 0 ? `${n(v.price)} ${ccy}/${String(v.unit).split('/')[0]}` : 'not bought (own supply)'}` }))
  const outputs: Flow[] = []
  const molecule = r.cost_basis?.molecule ?? r.run?.tea_inputs?.request?.fuel_id ?? 'Product'
  const tr = r.transfer
  // A stream the parent supplies is drawn once, as the internal transfer, not again as an unpriced input.
  const supplied = new Set((tr?.direction === 'IN_FROM_PARENT' ? tr.streams : []).map(x => STREAM(x.stream)))
  for (let i = inputs.length - 1; i >= 0; i--) if (supplied.has(inputs[i].label) && inputs[i].detail.endsWith('not bought (own supply)')) inputs.splice(i, 1)
  if (tr?.direction === 'IN_FROM_PARENT')
    tr.streams.forEach(s => inputs.unshift({ label: STREAM(s.stream), detail: `${n(s.quantity, 2)} ${s.unit} · from the parent project`, internal: true }))
  const product = Math.max(0, ...((bd.years ?? []) as any[]).map(y => Number(y.production_kg ?? 0))) / 1000
  const name = ({ h2: 'Hydrogen', e_methanol: 'e-Methanol', methanol: 'Methanol' } as Record<string, string>)[String(molecule).toLowerCase()] ?? String(molecule)
  outputs.push({ label: `${name} (product)`,
    detail: `${n(product, 1)} t/yr${r.reference_price ? ` · ${n(r.reference_price.value)} ${ccy}/kg (${r.reference_price.kind})` : ''}` })
  if (tr?.direction === 'OUT_TO_SUBPROJECT')
    tr.streams.forEach(s => outputs.push({ label: `${STREAM(s.stream)} to the subproject`, detail: `${n(s.quantity, 2)} ${s.unit} · eliminated in the consolidated view`, internal: true }))
  return { inputs, outputs, title: `${name} plant`, subtitle: `nameplate ${n((bd.production_kg_per_year_full ?? 0) / 1000, 1)} t/yr · utilisation ${pctTxt(bd.plant_utilization, 1)}` }
}

export function OperatingTab({ r }: { r: TeaResults }) {
  const ccy = r.currency, bd = breakdown(r), fy = fullYear(r), b = boundaryFlows(r)
  const variable = Object.entries(bd.variable_opex?.streams ?? {}).map(([k, v]) => ({ label: STREAM(k), value: Number(v) / 1e6 }))
  const fixed = Object.entries(bd.fixed_opex?.components ?? {}).filter(([, v]) => Number(v) > 0)
    .map(([k, v]) => ({ label: words(k), value: Number(v) / 1e6 })).sort((a, z) => z.value - a.value)
  return (
    <div className="space-y-8">
      <Panel title="System boundary" note="streams at the run's output; the internal transfer drawn dashed" testId="boundary">
        <BoundaryDiagram {...b} />
        <Legend items={[{ label: 'Purchased input (cost)', color: ROLE.outflow }, { label: 'Product sold (revenue)', color: ROLE.inflow },
          { label: 'Internal transfer (eliminated in the consolidated view)', color: '#64748b', line: true, dashed: true }]} />
      </Panel>
      <div className="grid gap-8 lg:grid-cols-2">
        <Panel title="Variable operating cost" note={`M ${ccy} per year at full output`} testId="variable-opex">
          {variable.some(v => v.value > 0) ? <HBars rows={variable} unit={`M ${ccy} per year`} />
            : <p className="text-[12px] text-slate-600">No purchased variable input: power comes from the plant's own solar field, whose cost is in capital.</p>}
          <Rows rows={variable.map(v => [v.label, n(v.value, 3)] as [string, string])} />
        </Panel>
        <Panel title="Revenue" note={`M ${ccy} per year`} testId="revenue">
          {fy ? <HBars rows={[{ label: 'Product sales', value: Number(fy.revenue) / 1e6 }]} color={ROLE.inflow} unit={`M ${ccy}, year ${fy.year} (highest output)`} />
            : <NotComputed what="Revenue" why={r.version_note ?? undefined} />}
          <p className="text-[12px] text-slate-700" data-testid="revenue-standing">{r.revenue_standing.label}.</p>
          <NotComputed what="Split contracted / uncontracted" why={r.not_computed.contracted_revenue_split} />
        </Panel>
      </div>
      <Panel title="Fixed operating cost" note={`M ${ccy} per year`} testId="fixed-opex">
        <HBars w={1240} rows={fixed} unit={`M ${ccy} per year`} />
      </Panel>
    </div>
  )
}

// ── Cash flow and returns ──────────────────────────────────────────────────────────────────────────────────────
const PHASE = { PRE_FID: 'Development (pre-FID)', CONSTRUCTION: 'Construction', 'CONSTRUCTION+OPERATIONS': 'Ramp-up', OPERATIONS: 'Operation' } as Record<string, string>

export function phases(timeline: any[]) {
  const out: { label: string; from: number; to: number }[] = []
  for (const row of timeline) {
    const label = PHASE[row.phase] ?? row.phase
    const last = out[out.length - 1]
    if (last && last.label === label) last.to = row.period
    else out.push({ label, from: row.period, to: row.period })
  }
  return out
}

export function CashTab({ r }: { r: TeaResults }) {
  const ccy = r.currency, res = results(r), cp = res.cash_profile
  const [disc, setDisc] = useState(false)
  if (!r.version) return <NotComputed what="Cash flow and returns" why={r.version_note ?? undefined} />
  const flows: number[] = res.flows?.unlevered ?? []
  const first: number = res.flows?.first_period ?? 0
  const periods = cp?.periods ?? flows.map((_, i) => first + i)
  const rate = r.rate.value
  const life = res.timing?.operating_life_years
  return (
    <div className="space-y-8">
      <Panel title="Net cash flow over the project life" note={`M ${ccy} per year, project level, before financing`} testId="cash-flow">
        <div className="flex gap-0 text-[12px]">
          {[['Undiscounted', false], [`Discounted at ${pctTxt(rate)}`, true]].map(([l, d]) => (
            <button key={String(l)} type="button" disabled={d === true && !cp}
              className={`border border-slate-300 px-3 py-1 ${disc === d ? 'bg-slate-800 text-white' : 'bg-white text-slate-700'} disabled:opacity-40`}
              onClick={() => setDisc(d as boolean)}>{String(l)}</button>))}
        </div>
        {cp ? <CashFlowChart periods={periods} unit={`M ${ccy}`} phases={phases(res.timeline ?? [])}
                flows={disc ? cp.discounted : flows} cumulative={disc ? cp.cumulative_discounted : cp.cumulative}
                lowest={disc ? null : cp.peak_requirement}
                positiveAt={disc ? cp.payback_discounted_years : cp.payback_undiscounted_years} />
          : <><CashFlowChart periods={periods} unit={`M ${ccy}`} phases={phases(res.timeline ?? [])} flows={flows} cumulative={[]} />
              <NotComputed what="Cumulative and discounted cash" why="This version was published before the PF engine reported its cash profile; a new version will carry it." /></>}
        <Legend items={[{ label: 'Net outflow', color: ROLE.outflow }, { label: 'Net inflow', color: ROLE.inflow },
          ...(cp ? [{ label: disc ? 'Cumulative cash, discounted' : 'Cumulative cash, undiscounted', line: true }] : [])]} />
      </Panel>
      <div className="grid gap-8 lg:grid-cols-2">
        <Panel title="Returns" note="project level, pre-financing" testId="returns-table">
          <Rows rows={[
            [`Net present value at ${pctTxt(rate)}`, M(res.npv_unlevered_eur), `M ${ccy}`],
            ['Unlevered IRR', res.unlevered_irr == null ? 'Not defined' : pctTxt(res.unlevered_irr, 2), r.rate.basis === 'STATED' ? `owner's rate ${pctTxt(rate)}` : `derived hurdle ${pctTxt(rate)}`],
            ['Levelised cost (break-even price, pre-tax)', n(r.run?.lcop), `${ccy}/kg`],
            ['Capital recovery, discounted', cp ? (cp.payback_discounted_years == null ? 'Not reached' : `${n(cp.payback_discounted_years, 1)} years`) : 'Not computed', life ? `within ${life}-year life` : ''],
            ['Capital recovery, undiscounted', cp ? (cp.payback_undiscounted_years == null ? 'Not reached' : `${n(cp.payback_undiscounted_years, 1)} years`) : (res.payback_years == null ? 'Not reached' : `${n(res.payback_years, 1)} years`), 'from FID'],
            ['Peak cumulative cash requirement', cp?.peak_requirement ? M(cp.peak_requirement.value) : 'Not computed', cp?.peak_requirement ? `M ${ccy}, year ${cp.peak_requirement.period}` : ''],
          ]} />
        </Panel>
        <Panel title="Phasing" note="as stored with the version" testId="phasing">
          <Rows rows={[
            ['COD', `${res.timing?.cod_months_after_fid ?? '—'} months after FID`, res.timing?.cod_basis ?? ''],
            ['Operating life', `${life ?? '—'} years`, ''],
            ...((res.construction ?? []) as any[]).map(c => [`Year ${c.period}: CAPEX`, M(c.capex), `debt ${M(c.debt_draw)} · equity ${M(c.equity)}`] as [string, string, string]),
          ]} />
        </Panel>
      </div>
    </div>
  )
}

// ── Sensitivity ────────────────────────────────────────────────────────────────────────────────────────────────
export function SensitivityTab({ r }: { r: TeaResults }) {
  const ccy = r.currency, rows = tornadoRows(r)
  return (
    <div className="space-y-8">
      <Panel title="Effect of each input on the levelised cost" note="one input at a time, as the TEA engine ran it" testId="tornado">
        <Tornado rows={rows.map(t => ({ label: t.label, low: t.low_lcop, high: t.high_lcop }))} base={Number(analysis(r).sensitivity?.base_lcop ?? r.run?.lcop)} unit={`Levelised cost, ${ccy}/kg`} />
        <Legend items={[{ label: 'Input moved down', color: '#64748b' }, { label: 'Input moved up', color: '#cbd5e1' }, { label: 'Base case', line: true }]} />
        <table className="w-full text-[12px]">
          <thead><tr className="border-b border-slate-400 text-left text-[10px] uppercase tracking-wide text-slate-500">
            <th className="py-1">Input</th><th className="text-right">Low</th><th className="text-right">Base</th><th className="text-right">High</th>
            <th className="text-right">Cost at low</th><th className="text-right">Cost at high</th><th className="pl-3">Range basis</th></tr></thead>
          <tbody>{rows.map(t => (
            <tr key={t.parameter} className="border-b border-slate-100">
              <td className="py-1">{t.label}</td><td className="text-right font-mono">{inputVal(t.low_input)}</td><td className="text-right font-mono">{inputVal(t.base_input)}</td>
              <td className="text-right font-mono">{inputVal(t.high_input)}</td><td className="text-right font-mono">{n(t.low_lcop)}</td><td className="text-right font-mono">{n(t.high_lcop)}</td>
              <td className="pl-3 text-[11px] text-slate-500">{t.range_basis}</td></tr>))}</tbody>
        </table>
      </Panel>
      <Panel title="One-way sensitivity curves"><NotComputed what="Curves" why={r.not_computed.one_way_curves} /></Panel>
    </div>
  )
}
