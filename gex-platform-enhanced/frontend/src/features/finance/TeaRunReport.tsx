// Screen part: the results of one TEA run, inside the Calculation chain (step 2).
/**
 * The run as stored when it was made (JML, 20 Nov 2026). Nothing here is recomputed:
 * every figure is read from the run's record, so the report reference prints the same
 * numbers next month. Dense tables, units on every figure, the basis of every factor,
 * no verdicts. The TEA is pre-tax and unfinanced: NPV, IRR, payback and tax are shown on the
 * Returns tab, READ from the returns version that cites this run (JML, 26 Nov 2026), never computed
 * here, and never against a hurdle.
 *
 * Tabs: Overview · Capital · Operating costs · Cost by year · Sensitivity · Gabillon · Returns.
 * Print: every tab in order as numbered sections, then the basis of preparation, on A4 with the
 * report reference and page numbers in the footer (TeaReportSections.tsx).
 * Graphs (TeaCharts.tsx): cost per kg on Overview, cost by year, Gabillon price vs required price.
 * Gabillon (PF engine) is used wherever it applies: the product's levelised Gabillon price
 * beside the required price, and the GEX index forward's 90% band on capital. No Monte Carlo.
 *
 * House style (docs/GEX_UI_Reform_Project_Edit.md): one monospaced status line, no icons,
 * uppercase muted labels, numbers right-aligned in tabular figures with their unit, and a
 * standing on every figure (CALCULATED · STATED · DEFAULT · MODEL). The same sheets, in the
 * same order, are in the exported workbook (core/tea_report_workbook.py).
 */
import { Component, useEffect, useState, type ReactNode } from 'react'
import { createPortal, flushSync } from 'react-dom'
import { foot, label, nf, td, tdr, tdt, th, thr } from '@/lib/houseStyle'
import { CostByYearChart, CostPerKgBar, GabillonPriceChart } from './TeaCharts'
import { capitalLine } from './capitalLines'
import { defaultBasisFor, feedLine, formatTime, indexLabel, personLabel, versionLabel } from './teaDisplay'
import { BasisOfPreparation, CostEscalation, ReturnsSection } from './TeaReportSections'

/* eslint-disable @typescript-eslint/no-explicit-any */
const TABS = ['Overview', 'Capital', 'Operating costs', 'Cost by year', 'Sensitivity', 'Cost index and market reference', 'Returns'] as const
// The committee print: every tab in this order, numbered, then the basis of preparation.
const PRINT_TITLES: Record<Tab, string> = {
  'Overview': 'Summary', 'Capital': 'Capital cost and escalation', 'Operating costs': 'Operating cost',
  'Cost by year': 'Cost by year', 'Sensitivity': 'Sensitivity', 'Cost index and market reference': 'Cost index and market reference', 'Returns': 'Returns',
}
type Tab = typeof TABS[number]

const m = (n: number | null | undefined) => (n == null ? '—' : nf(n / 1e6, 2))
const pct = (n: number | null | undefined, d = 1) => (n == null ? '—' : `${nf(n * 100, d)}%`)

/** CALCULATED · STATED · DEFAULT · MODEL — what a figure rests on, in one word. */
function Standing({ s }: { s: string }) {
  return <span className="font-mono text-[10px] tracking-wide text-slate-600">{s}</span>
}

/** The run's verification state (UNVERIFIED · SUBMITTED · CONFIRMED · AUDITED), no icon. */
function StateChip({ b }: { b: any }) {
  const [word, tone] = b.state === 'verified' && b.review_basis === 'INDEPENDENT'
    ? ['CONFIRMED', 'border-teal-700 bg-teal-700 text-white']
    : b.state === 'superseded' ? ['SUPERSEDED', 'border-slate-400 text-slate-500']
    : ['SUBMITTED', 'border-amber-600 text-amber-800']
  const title = word === 'CONFIRMED' ? `Independently reviewed by ${b.reviewed_by_company ?? 'the appointed reviewer'}`
    : word === 'SUBMITTED' ? (b.state === 'verified' ? (b.review_basis === 'TEST'
      ? 'TEST review by a test account; not independent' : "Owner's internal review only; not independent")
      : 'Not yet reviewed') : 'A later run replaces it'
  return <span data-testid="state-chip" title={title} className={`border px-1 font-mono text-[10px] font-semibold ${tone}`}>{word}</span>
}

const OPEX_LABEL: Record<string, string> = {
  operating_labor: 'Operating labour', supervision: 'Supervision', direct_salary_overhead: 'Direct salary overhead',
  laboratory_charges: 'Laboratory', maintenance: 'Maintenance', taxes_insurance: 'Taxes and insurance',
  rent_of_land: 'Rent of land', environmental_charges: 'Environmental charges', operating_supplies: 'Operating supplies',
  general_plant_overhead: 'General plant overhead', interest_working_capital: 'Interest on working capital',
  patents_royalties: 'Patents and royalties', distribution_selling: 'Distribution and selling', rnd: 'Research and development',
}
// OpenPyTEA component key -> the name its default carries in defaults_used.
const DEFAULT_NAME: Record<string, string> = { interest_working_capital: 'working_capital_interest' }
const COMPONENT_STATED: Record<string, string> = {
  supervision: 'supervision_costs', maintenance: 'maintenance_costs', taxes_insurance: 'taxes_insurance_costs',
  rent_of_land: 'rent_of_land_costs', distribution_selling: 'distribution_selling_costs', rnd: 'RnD_costs',
}

export function InputsChip({ status }: { status: any }) {
  const [open, setOpen] = useState(false)
  if (!status) return null
  const text = status.unchanged === true ? 'Inputs unchanged since this run'
    : status.unchanged === false ? 'Inputs changed since this run' : 'Inputs not fully checked'
  const tone = status.unchanged === true ? 'border-emerald-700 text-emerald-900'
    : status.unchanged === false ? 'border-amber-700 text-amber-900' : 'border-slate-500 text-slate-700'
  // a status-line chip: square, monospaced, no fill
  return (
    <span className="inline-block">
      <button type="button" data-testid="inputs-chip" onClick={() => setOpen(!open)}
        className={`border px-1 py-0 font-mono text-[10px] font-semibold ${tone}`}>{text}</button>
      {open && <table className="mt-1 text-[11px]"><tbody>{status.checks.map((c: any) => (
        <tr key={c.check}><td className="pr-2 font-semibold">{c.result}</td><td className="pr-2">{c.check}</td><td>{c.detail}</td></tr>
      ))}</tbody></table>}
    </span>
  )
}

function Overview({ b, a, ccy }: { b: any; a: any; ccy: string }) {
  const bd = a.breakdown
  const pk = bd.per_kg
  const varTotal = Object.values(pk.variable as Record<string, number>).reduce((s, v) => s + v, 0)
  const fixTotal = Object.values(pk.fixed as Record<string, number>).reduce((s, v) => s + v, 0)
  const cap = bd.capital_costs
  const fullT = bd.production_kg_per_year_full / 1000
  const row = (f: string, v: string, u: string, st: string, basis: ReactNode, strong = false) => (
    <tr><td className={`${td} ${strong ? 'font-semibold' : ''}`}>{f}</td><td className={`${tdr} ${strong ? 'font-semibold' : ''}`}>{v}</td>
      <td className={td}>{u}</td><td className={td}><Standing s={st} /></td><td className={td}>{basis}</td></tr>)
  return (
    <div className="grid gap-x-6 gap-y-3 lg:grid-cols-[3fr_2fr]">
      <div>
        <div className={label}>Headline</div>
        <table className="w-full text-xs">
          <thead><tr><th className={th}>Figure</th><th className={thr}>Value</th><th className={th}>Unit</th><th className={th}>Standing</th><th className={th}>Basis</th></tr></thead>
          <tbody>
            {row('Required price (LCOP)', nf(b.lcop, 3), `${ccy}/kg`, 'CALCULATED', <>Discounted cost ÷ discounted output at {pct(bd.discount_rate)}; pre-tax, no debt</>, true)}
            {row('Fixed capital', m(cap.fixed_capital), `M ${ccy}`, 'CALCULATED', <>ISBL + OSBL + D&amp;E + contingency (Capital tab)</>)}
            {row('Working capital', m(cap.working_capital), `M ${ccy}`, 'CALCULATED', 'Not in fixed capital; returned in the last year')}
            {row('Operating cost, full output', m(bd.variable_opex.total + bd.fixed_opex.total), `M ${ccy}/yr`, 'CALCULATED', <>Variable {m(bd.variable_opex.total)} + fixed {m(bd.fixed_opex.total)}</>)}
            {row('Output, full rate', nf(fullT), 't/yr', 'STATED', <>Nameplate × utilisation {nf(bd.plant_utilization, 2)}</>)}
            {row('Operating life', String(bd.project_lifetime), 'years', 'STATED', 'Including construction')}
          </tbody>
        </table>
      </div>
      <div>
        <div className={label}>Cost per kg</div>
        <table className="w-full text-xs" data-testid="cost-per-kg">
          <thead><tr><th className={th}>Part</th><th className={thr}>{ccy}/kg</th><th className={thr}>Share</th></tr></thead>
          <tbody>
            <tr><td className={td}>Capital (fixed + working, discounted)</td><td className={tdr}>{nf(pk.capital, 3)}</td><td className={tdr}>{pct(pk.capital / b.lcop, 0)}</td></tr>
            {Object.entries(pk.variable as Record<string, number>).map(([k, v]) => (
              <tr key={k}><td className={`${td} pl-4`}>{k}</td><td className={tdr}>{nf(v, 3)}</td><td className={tdr}>{pct(v / b.lcop, 0)}</td></tr>))}
            <tr><td className={td}>Variable, total</td><td className={tdr}>{nf(varTotal, 3)}</td><td className={tdr}>{pct(varTotal / b.lcop, 0)}</td></tr>
            <tr><td className={td}>Fixed operating (Operating costs tab)</td><td className={tdr}>{nf(fixTotal, 3)}</td><td className={tdr}>{pct(fixTotal / b.lcop, 0)}</td></tr>
            {pk.by_product_credit !== 0 && <tr><td className={td}>By-product revenue</td><td className={tdr}>{nf(pk.by_product_credit, 3)}</td><td className={tdr}>{pct(pk.by_product_credit / b.lcop, 0)}</td></tr>}
            <tr><td className={tdt}>LCOP</td><td className={`${tdt} text-right font-mono tabular-nums`}>{nf(pk.levelized_cost, 3)}</td><td className={`${tdt} text-right font-mono`}>100%</td></tr>
          </tbody>
        </table>
      </div>
      <div className="lg:col-span-2"><CostPerKgBar pk={pk} ccy={ccy} /></div>
      <p className={`${foot} lg:col-span-2`}>{bd.note} The parts add back to the LCOP (difference {nf(Math.abs(pk.check) < 5e-7 ? 0 : pk.check, 6)}).</p>
      <div className="lg:col-span-2"><MarketReference mr={a.market_reference} compact /></div>
    </div>
  )
}

/** The product's Gabillon price (PF engine) on the LCOP's own levelised basis. */
function MarketReference({ mr, compact = false }: { mr: any; compact?: boolean }) {
  if (!mr) return <p className={foot}>Market reference: not recorded for this run (runs before 21 Nov 2026).</p>
  if (!mr.applies) return <p className={foot} data-testid="market-reference-none">Market reference: {mr.reason}</p>
  const st = `MODEL · ${mr.calibration_status}`
  return (
    <div data-testid="market-reference">
      <div className={label}>Market reference · {mr.model} · {mr.molecule}</div>
      <table className="w-full text-xs">
        <thead><tr><th className={th}>Figure</th><th className={thr}>{mr.unit}</th><th className={th}>Standing</th><th className={th}>Basis</th></tr></thead>
        <tbody>
          <tr><td className={`${td} font-semibold`}>Required price, this run</td><td className={`${tdr} font-semibold`}>{nf(mr.required_price, 3)}</td><td className={td}><Standing s="CALCULATED" /></td><td className={td}>LCOP</td></tr>
          <tr><td className={td}>Gabillon price, levelised (real)</td><td className={tdr}>{nf(mr.levelised_price, 3)}</td><td className={td}><Standing s={st} /></td><td className={td}>{mr.basis}</td></tr>
          <tr><td className={tdt}>Difference</td><td className={`${tdt} text-right font-mono tabular-nums`}>{nf(mr.difference, 3)}</td><td className={tdt}><Standing s="CALCULATED" /></td><td className={tdt}>Required price − Gabillon price</td></tr>
          {!compact && <>
            <tr><td className={td}>Gabillon spot</td><td className={tdr}>{nf(mr.spot, 3)}</td><td className={td}><Standing s={st} /></td><td className={td}>{mr.calibration_status === 'SEED' ? `Seed parameters dated ${mr.last_calibrated ?? '—'}; never calibrated to market data` : `Calibrated ${mr.last_calibrated}`}</td></tr>
            <tr><td className={td}>Long-run equilibrium (e^μ)</td><td className={tdr}>{nf(mr.long_term_equilibrium, 3)}</td><td className={td}><Standing s={st} /></td><td className={td}>Mean-reversion half-life {nf(mr.half_life_months, 1)} months</td></tr>
            <tr><td className={td}>Capex floor</td><td className={tdr}>{nf(mr.capex_floor, 3)}</td><td className={td}><Standing s={st} /></td><td className={td}>{mr.floor_source ?? 'Gabillon parameter'}</td></tr>
            <tr><td className={td}>Entered selling price</td><td className={tdr}>{mr.entered_price ? nf(mr.entered_price.price, 3) : '—'}</td>
              <td className={td}><Standing s={mr.entered_price ? 'STATED' : ''} /></td><td className={td}>{mr.entered_price ? mr.entered_price.source : 'Not stated on the cost basis'}</td></tr>
          </>}
        </tbody>
      </table>
      <p className={foot}>{mr.standing} {mr.n_observations ?? 0} market observations.</p>
    </div>
  )
}

/** What a default applies to, without restating that it is a default: the Standing column says
 *  DEFAULT, and the footnote says once what that means (JML, 24 Nov 2026). */
export function defaultBasis(basis: string | undefined): string {
  const s = String(basis ?? '').replace(/^OpenPyTEA default\s*/i, '').trim()
  if (!s) return '—'
  return s.startsWith('for ') ? `Factor ${s}` : s.startsWith('(') ? s.slice(1, -1) : s
}

export const DEFAULT_NOTE = "DEFAULT = the TEA engine's own value, applied because the cost basis states none. State it on the cost basis to replace it."

function factorStanding(defaults: any[], name: string): string {
  return defaults.some((x: any) => x.name === name) ? 'DEFAULT' : 'STATED'
}

function factorBasis(defaults: any[], name: string, stated?: string): string {
  const d = defaults.find((x: any) => x.name === name)
  if (d) return defaultBasis(d.basis)
  return stated ?? 'stated'
}

function Capital({ a, req, defaults, ccy, cb }: { a: any; req: any; defaults: any[]; ccy: string; cb?: any }) {
  const bd = a.breakdown
  const cap = bd.capital_costs
  const quotes: any[] = req?.quote_plant?.equipment ?? []
  const q = req?.quote_plant ?? {}
  const sumDirect = bd.equipment.reduce((s: number, e: any) => s + e.direct_cost, 0)
  const cbLines: any[] = cb?.result?.equipment_lines ?? []
  const escLines: any[] = a.escalation?.lines ?? []
  const priceYear = (e: any) => {
    const l = escLines.find((x: any) => x.name === e.name)
    return l && !l.price_year_stated ? `not stated (${e.cost_year})` : e.cost_year
  }
  return (
    <div className="space-y-2">
      <div className={label} data-testid="priced-from">
        Lines priced from cost basis {cb ? `v${cb.version_number}` : 'version'}{cb?.content_sha256 ? ` · ${String(cb.content_sha256).slice(0, 10)}` : ''}</div>
      <table className="w-full text-xs" data-testid="capital-lines">
        <thead><tr><th className={thr}>Price year</th><th className={th}>Line</th><th className={thr}>Qty</th><th className={th}>Source</th>
          <th className={thr}>Price as stated, M {ccy}</th><th className={thr}>At cost base {bd.equipment[0]?.target_year}, M {ccy}</th></tr></thead>
        <tbody>
          {bd.equipment.map((e: any) => {
            const qq = quotes.find((x: any) => x.name === e.name)
            const l = capitalLine(e.name, qq, cbLines)
            return <tr key={e.name}><td className={tdr}>{priceYear(e)}</td><td className={td}>{l.name}</td>
              <td className={tdr}>{l.qty ?? '—'}</td><td className={td}>{qq ? l.source : e.category}</td>
              <td className={tdr}>{qq ? m(qq.installed_cost) : '—'}</td><td className={tdr}>{m(e.direct_cost)}</td></tr>
          })}
          <tr><td className={tdt} colSpan={5}>Lines, total</td><td className={`${tdt} text-right font-mono tabular-nums`}>{m(sumDirect)}</td></tr>
        </tbody>
      </table>
      <table className="w-full text-xs" data-testid="capital-build-up">
        <thead><tr><th className={th}>Build-up</th><th className={thr}>M {ccy}</th><th className={thr}>Factor</th><th className={th}>Standing</th><th className={th}>Basis</th></tr></thead>
        <tbody>
          <tr><td className={td}>ISBL</td><td className={tdr}>{m(cap.isbl)}</td><td className={tdr}>× {nf(bd.location_factor ?? 1, 2)}</td><td className={td}><Standing s="STATED" /></td>
            <td className={td}>Lines × location factor{q.loc_factor_basis ? ` (${q.loc_factor_basis})` : ''}{req?.quote_plant ? '; quotes taken as installed, no install factors' : ''}</td></tr>
          <tr><td className={td}>OSBL</td><td className={tdr}>{m(cap.osbl)}</td><td className={tdr}>{pct(cap.osbl / cap.isbl)} of ISBL</td><td className={td}><Standing s={factorStanding(defaults, 'openpytea.osbl_factor')} /></td>
            <td className={td}>{factorBasis(defaults, 'openpytea.osbl_factor', q.osbl_factor_basis ? String(q.osbl_factor_basis).replace(/^STATED:\s*/, '') : undefined)}</td></tr>
          <tr><td className={td}>Design and engineering</td><td className={tdr}>{m(cap.design_and_engineering)}</td>
            <td className={tdr}>{pct(cap.design_and_engineering / (cap.isbl + cap.osbl))} of ISBL+OSBL</td><td className={td}><Standing s={factorStanding(defaults, 'openpytea.de_factor')} /></td><td className={td}>{factorBasis(defaults, 'openpytea.de_factor')}</td></tr>
          <tr><td className={td}>Contingency</td><td className={tdr}>{m(cap.contingency)}</td>
            <td className={tdr}>{pct(cap.contingency / (cap.isbl + cap.osbl))} of ISBL+OSBL</td><td className={td}><Standing s={factorStanding(defaults, 'openpytea.contingency_factor')} /></td>
            <td className={td}>{factorBasis(defaults, 'openpytea.contingency_factor', req?.quote_plant ? 'On the cost basis' : undefined)}</td></tr>
          <tr><td className={tdt}>Fixed capital</td><td className={`${tdt} text-right font-mono tabular-nums`}>{m(cap.fixed_capital)}</td><td className={tdt} /><td className={tdt}><Standing s="CALCULATED" /></td><td className={tdt} /></tr>
          <tr><td className={td}>Working capital</td><td className={tdr}>{m(cap.working_capital)}</td><td className={tdr}>{pct(cap.working_capital / cap.fixed_capital)} of fixed capital</td><td className={td}><Standing s={factorStanding(defaults, 'openpytea.working_capital')} /></td>
            <td className={td}>{factorBasis(defaults, 'openpytea.working_capital')}; not in fixed capital</td></tr>
        </tbody>
      </table>
      <p className={foot} data-testid="default-note-capital">{DEFAULT_NOTE}</p>
      <p className={foot}>Fixed capital is the plant, not the funding requirement: interest during construction, financing fees,
        development and owner's costs and reserves are sized in the financing case (step 3).</p>
      <CostEscalation esc={a.escalation} ccy={ccy} />
    </div>
  )
}

function Operating({ a, req, defaults, ccy, b }: { a: any; req: any; defaults: any[]; ccy: string; b: any }) {
  const bd = a.breakdown
  const streams: Record<string, any> = req?.quote_plant?.variable_opex ?? {}
  const q = req?.quote_plant ?? {}
  const stated: Record<string, number> = q.fixed_opex_components ?? {}
  const fixed = Object.entries(bd.fixed_opex.components as Record<string, number>)
  const rows = fixed.map(([k, v]) => {
    const dname = `openpytea.${DEFAULT_NAME[k] ?? k}`
    const d = defaults.find((x: any) => x.name === dname)
    const statedKey = COMPONENT_STATED[k] ?? k
    // the Standing column carries STATED / DEFAULT; the basis says only what the figure is
    const labour = k === 'operating_labor' && q.operators_hired
    const isStated = labour || stated[statedKey] != null
    const basis = labour ? `${nf(q.operators_hired)} operators × ${nf(q.operator_hourly_rate, 2)} ${ccy}/h`
      : isStated ? 'On the cost basis' : d ? `${d.value} ${defaultBasisFor(dname, defaultBasis(d.basis), b.engine_version)}` : '—'
    const standing = isStated ? 'STATED' : d ? 'DEFAULT' : ''
    return { k, v, basis, standing, onCapital: !!d && /ISBL|OSBL/.test(d.basis) }
  })
  const onCapital = rows.filter(r => r.onCapital).reduce((s, r) => s + r.v, 0)
  const util: number = bd.plant_utilization
  const balance: any[] = b.tea_inputs?.feedstock_balance ?? []
  return (
    <div className="space-y-2">
      <div className={label} data-testid="utilisation">
        Plant utilisation {nf(util, 3)} · TEA assumption capacity_factor, stated with the run (share of the year at nameplate)</div>
      <table className="w-full text-xs" data-testid="variable-opex">
        <thead><tr><th className={th}>Variable input</th><th className={thr}>Per day</th><th className={th}>Unit</th>
          <th className={thr}>Price, {ccy}</th><th className={th}>Source</th><th className={thr}>M {ccy}/yr</th></tr></thead>
        <tbody>
          {Object.entries(bd.variable_opex.streams as Record<string, number>).map(([k, v]) => {
            const s = streams[k]
            return <tr key={k}><td className={td}>{k}</td><td className={tdr}>{s ? nf(s.consumption, 1) : '—'}</td><td className={td}>{s?.unit ?? '—'}</td>
              <td className={tdr}>{s ? nf(s.price, 3) : '—'}</td>
              <td className={td}>{s ? feedLine(k, balance, s.source, b.registry_refs, b.people) : '—'}</td><td className={tdr}>{m(v)}</td></tr>
          })}
          <tr><td className={tdt} colSpan={5}>Variable, at {nf(util * 100, 1)}% utilisation</td><td className={`${tdt} text-right font-mono tabular-nums`}>{m(bd.variable_opex.total)}</td></tr>
        </tbody>
      </table>
      <p className={foot} data-testid="variable-note">Each row: per day × price × 365 × utilisation {nf(util, 3)}, from the unrounded stored values.
        Patents and royalties, distribution and selling, and R&amp;D are shares of the cash cost of production, which includes the variable cost at this utilisation.</p>
      <table className="w-full text-xs" data-testid="fixed-opex">
        <thead><tr><th className={th}>Fixed cost</th><th className={thr}>M {ccy}/yr</th><th className={th}>Standing</th><th className={th}>Basis</th></tr></thead>
        <tbody>
          {rows.map(r => <tr key={r.k}><td className={td}>{OPEX_LABEL[r.k] ?? r.k}{r.onCapital ? ' †' : ''}</td><td className={tdr}>{m(r.v)}</td><td className={td}><Standing s={r.standing} /></td><td className={td}>{r.basis}</td></tr>)}
          <tr><td className={tdt}>Fixed, per year in production</td><td className={`${tdt} text-right font-mono tabular-nums`}>{m(bd.fixed_opex.total)}</td><td className={tdt}><Standing s="CALCULATED" /></td><td className={tdt} /></tr>
        </tbody>
      </table>
      <p className={foot} data-testid="default-note-opex">{DEFAULT_NOTE}</p>
      <p className={foot}>† Set as a percentage of capital: {m(onCapital)} M {ccy}/yr, {pct(onCapital / bd.fixed_opex.total, 0)} of fixed cost.
        These move with the capital estimate; state the real figure on the cost basis to replace a default.</p>
    </div>
  )
}

function CostByYear({ a, ccy }: { a: any; ccy: string }) {
  const bd = a.breakdown
  const ys: any[] = bd.years
  const sum = (f: (y: any) => number) => ys.reduce((s, y) => s + f(y), 0)
  const dCost = sum(y => y.cost * y.discount_factor)
  const dProd = sum(y => y.production_kg * y.discount_factor)
  return (
    <div className="space-y-2">
      <CostByYearChart years={ys} ccy={ccy} />
      <div className="max-h-96 overflow-auto">
        <table className="w-full text-xs" data-testid="cost-by-year">
          <thead className="sticky top-0 bg-[var(--surface)]"><tr><th className={thr}>Year</th><th className={thr}>Output, t</th><th className={thr}>Capital</th>
            <th className={thr}>Fixed</th><th className={thr}>Variable</th><th className={thr}>By-product</th><th className={thr}>Cost</th><th className={thr}>Discount factor</th></tr></thead>
          <tbody>
            {ys.map(y => <tr key={y.year}><td className={tdr}>{y.year}</td><td className={tdr}>{nf(y.production_kg / 1000)}</td><td className={tdr}>{m(y.capital)}</td>
              <td className={tdr}>{m(y.fixed_opex)}</td><td className={tdr}>{m(y.variable_opex)}</td><td className={tdr}>{m(-y.by_product_revenue)}</td>
              <td className={tdr}>{m(y.cost)}</td><td className={tdr}>{nf(y.discount_factor, 4)}</td></tr>)}
          </tbody>
        </table>
      </div>
      <p className={foot}>M {ccy}. Discounted cost {m(dCost)} M {ccy} ÷ discounted output {nf(dProd / 1000)} t = {nf(dCost / dProd, 3)} {ccy}/kg (the LCOP).
        Revenue, tax and debt are not here: they are the financing case's.</p>
    </div>
  )
}

function Sensitivity({ s, base }: { s: any; base: number }) {
  if (!s || s.error) return <p className="text-xs">Not recorded for this run{s?.error ? `: ${s.error}` : ''}.</p>
  const rows: any[] = s.tornado
  const span = Math.max(...rows.map(r => Math.max(Math.abs(r.low_lcop - base), Math.abs(r.high_lcop - base))), 1e-9)
  const bar = (v: number) => `${(Math.abs(v - base) / span) * 50}%`
  return (
    <div className="space-y-2">
      <table className="w-full text-xs" data-testid="tornado">
        <thead><tr><th className={th}>Lever</th><th className={thr}>Base</th><th className={thr}>Low – high</th><th className={th}>Unit</th>
          <th className={thr}>LCOP low</th><th className={thr}>LCOP high</th><th className={th} style={{ width: '18%' }}>Swing around {nf(base, 3)}</th><th className={th}>Range basis</th></tr></thead>
        <tbody>
          {rows.map(r => {
            const lo = Math.min(r.low_lcop, r.high_lcop), hi = Math.max(r.low_lcop, r.high_lcop)
            const big = Math.abs(r.base_input ?? 0) >= 1e5
            const v = (x: number) => (big ? m(x) : nf(x, 2))
            return <tr key={r.parameter}><td className={td}>{r.label ?? r.parameter}</td><td className={tdr}>{v(r.base_input)}</td>
              <td className={tdr}>{v(r.low_input)} – {v(r.high_input)}</td><td className={td}>{big ? `M ${r.unit}` : r.unit ?? ''}</td>
              <td className={tdr}>{nf(r.low_lcop, 3)}</td><td className={tdr}>{nf(r.high_lcop, 3)}</td>
              <td className={td}><div className="relative h-3 bg-[var(--surface-hover,#f1f5f9)]">
                <div className="absolute inset-y-0 bg-[#527f7a]" style={{ right: '50%', width: bar(lo) }} />
                <div className="absolute inset-y-0 bg-[#b48750]" style={{ left: '50%', width: bar(hi) }} />
                <div className="absolute inset-y-0 left-1/2 w-px bg-black" /></div></td>
              <td className={td}>{r.range_basis}</td></tr>
          })}
        </tbody>
      </table>
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-slate-600" aria-label="Sensitivity chart legend">
        <span className="inline-flex items-center gap-1"><span className="h-2 w-3 bg-[#527f7a]" aria-hidden="true" />Lower LCOP</span>
        <span className="inline-flex items-center gap-1"><span className="h-2 w-3 bg-[#b48750]" aria-hidden="true" />Higher LCOP</span>
      </div>
      <p className={foot}>Each lever moved alone; every point is a full run of the same plant. Ranges are screening conventions until a governed range exists.
        The cost-index range is Gabillon's (Cost index and market reference tab); electricity has no Gabillon range because power is not storable.</p>
    </div>
  )
}

function IndexBand({ ib, ccy, defaults = [] }: { ib: any; ccy: string; defaults?: any[] }) {
  if (!ib || ib.error) return <p className="text-xs">Not recorded for this run{ib?.error ? `: ${ib.error}` : ''}.</p>
  const flat = ib.applies && ib.index_low.fixed_capital === ib.base.fixed_capital && ib.index_high.fixed_capital === ib.base.fixed_capital
  const unstated = defaults.find((d: any) => d.name === 'quote.cost_year')
  return (
    <div className="space-y-2 text-xs">
      <p>GEX index forward: the Gabillon two-factor P-forward calibrated on the published cost index history (PF engine); 90% band, every forward
        year at its 5% value, then at its 95% value, together. The index moves only the lines priced in an earlier year; a line priced in the
        cost-base year is not escalated.</p>
      {flat && <p data-testid="index-band-flat" className="font-semibold">No line is priced before the cost-base year, so the index moves nothing: the band is zero.
        {unstated ? ` ${unstated.basis}.` : ''} A line whose real price year is earlier must state it, or this band understates the uncertainty.</p>}
      {!ib.applies ? <p data-testid="index-band-none">{ib.reason}</p> : <>
        <table className="w-full" data-testid="index-band">
          <thead><tr><th className={thr}>Year</th><th className={thr}>GEX index 5%</th><th className={thr}>Expected</th><th className={thr}>GEX index 95%</th><th className={th}>Approved row</th></tr></thead>
          <tbody>{Object.entries(ib.years as Record<string, any>).map(([y, f]) => (
            <tr key={y}><td className={tdr}>{y}</td><td className={tdr}>{nf(f.low, 1)}</td><td className={tdr}>{nf(f.value, 1)}</td><td className={tdr}>{nf(f.high, 1)}</td><td className={`${td} font-mono`}>{String(f.ref_id).slice(0, 8)}</td></tr>))}</tbody>
        </table>
        <table className="w-full">
          <thead><tr><th className={th}>Case</th><th className={thr}>Fixed capital, M {ccy}</th><th className={thr}>LCOP, {ccy}/kg</th></tr></thead>
          <tbody>
            <tr><td className={td}>Index at 5%</td><td className={tdr}>{m(ib.index_low.fixed_capital)}</td><td className={tdr}>{nf(ib.index_low.lcop, 3)}</td></tr>
            <tr><td className={td}>Expected (this run)</td><td className={tdr}>{m(ib.base.fixed_capital)}</td><td className={tdr}>{nf(ib.base.lcop, 3)}</td></tr>
            <tr><td className={td}>Index at 95%</td><td className={tdr}>{m(ib.index_high.fixed_capital)}</td><td className={tdr}>{nf(ib.index_high.lcop, 3)}</td></tr>
          </tbody>
        </table>
      </>}
      <div><span className="font-semibold">Not in this band:</span><ul className="ml-4 list-disc">{(ib.not_covered ?? []).map((n: string) => <li key={n}>{n}</li>)}</ul></div>
    </div>
  )
}

/** The product's market reference and the cost index. Since 9 Dec 2026 only the SECOND is
 *  Gabillon's: that model calibrates the CEPCI forward curve and nothing else, so the market
 *  reference reports why it does not apply instead of a curve. */
function Gabillon({ a, ccy, defaults }: { a: any; ccy: string; defaults: any[] }) {
  const mr = a.market_reference
  return (
    <div className="space-y-2">
      <section>
        {mr?.circular && <p data-testid="gabillon-circular" className="mb-1 border-l-2 border-amber-700 pl-2 text-xs font-semibold">{mr.circular_reason}</p>}
        <MarketReference mr={mr} />
        {mr?.applies && <div className="mt-2"><GabillonPriceChart mr={mr} /></div>}
        {mr?.applies && <p className={foot}>Forward curve only: the price range around it would come from Monte Carlo paths, and none is drawn (JML, 26 Nov 2026).
          {mr.by_products_note ? ` ${mr.by_products_note}` : ''}</p>}
        {mr?.applies && <div className="mt-2 max-h-64 overflow-auto">
          <table className="w-full text-xs" data-testid="gabillon-deck">
            <thead className="sticky top-0 bg-[var(--surface)]"><tr><th className={thr}>Year</th><th className={thr}>Operating year</th>
              <th className={thr}>Nominal, {mr.unit}</th><th className={thr}>Real, {mr.unit}</th></tr></thead>
            <tbody>{mr.years.map((y: any) => <tr key={y.year}><td className={tdr}>{y.year}</td><td className={tdr}>{y.operating_year}</td>
              <td className={tdr}>{nf(y.price_nominal, 3)}</td><td className={tdr}>{nf(y.price_real, 3)}</td></tr>)}</tbody>
          </table>
        </div>}
      </section>
      <section>
        <div className={label}>Cost index · GEX index forward (Gabillon P-forward, approved rows)</div>
        <IndexBand ib={a.index_band} ccy={ccy} defaults={defaults} />
      </section>
    </div>
  )
}

/** One run's results must never take the whole page down (the 3 Nov blank login lesson). */
class ReportBoundary extends Component<{ children: ReactNode }, { error: string | null }> {
  state = { error: null as string | null }
  static getDerivedStateFromError(e: Error) { return { error: e.message } }
  render() {
    return this.state.error
      ? <p className="text-xs text-red-800" data-testid="report-error">This run's results could not be shown: {this.state.error}</p>
      : this.props.children
  }
}

export function TeaRunReport({ b, cb }: { b: any; cb?: any }) {
  return <ReportBoundary><TeaRunReportBody b={b} cb={cb} /></ReportBoundary>
}

function TeaRunReportBody({ b, cb }: { b: any; cb?: any }) {
  const [tab, setTab] = useState<Tab>('Overview')
  const [printing, setPrinting] = useState(false)
  const ti = b.tea_inputs ?? {}
  const a = ti.analysis
  useEffect(() => {
    // Cmd/Ctrl+P prints the committee view too, not the page around it.
    const before = () => flushSync(() => setPrinting(true))
    const after = () => setPrinting(false)
    window.addEventListener('beforeprint', before)
    window.addEventListener('afterprint', after)
    return () => { window.removeEventListener('beforeprint', before); window.removeEventListener('afterprint', after) }
  }, [])
  if (!a?.breakdown) {
    return <p className="text-xs text-[var(--text-muted)]" data-testid="report-not-recorded">
      This run was made before results were recorded with each run (20 Nov 2026): only its headline figures exist. Run the TEA again from the same cost basis for the full results.</p>
  }
  const ccy = a.breakdown.currency
  const defaults: any[] = ti.defaults_used ?? []
  const cepci = indexLabel(a.cost_basis?.cepci_basis)
  const section = (t: Tab) => (
    t === 'Overview' ? <Overview b={b} a={a} ccy={ccy} />
      : t === 'Capital' ? <Capital a={a} req={ti.request} defaults={defaults} ccy={ccy} cb={cb} />
      : t === 'Operating costs' ? <Operating a={a} req={ti.request} defaults={defaults} ccy={ccy} b={b} />
      : t === 'Cost by year' ? <CostByYear a={a} ccy={ccy} />
      : t === 'Sensitivity' ? <Sensitivity s={a.sensitivity} base={b.lcop} />
      : t === 'Cost index and market reference' ? <Gabillon a={a} ccy={ccy} defaults={defaults} />
      : <ReturnsSection projectId={b.project_id} claimId={b.claim_id} />)
  const statusLine = (
    <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1 border-b border-slate-400 pb-1 font-mono text-[11px] text-slate-700" data-testid="status-line">
      <span data-testid="engine-version">{versionLabel(b.engine_version)}</span>
      <span>·</span><span data-testid="cepci-basis" title={cepci.rowId ? `Approved reference row ${cepci.rowId}` : undefined}>{cepci.text || `cost year ${a.cost_basis?.cost_year}`}</span>
      <span>·</span><span>{ccy}</span>
      <span>·</span><span data-testid="run-by">run {formatTime(b.created_at)}<span className="hidden print:inline"> · {formatTime(b.created_at, 'UTC').slice(0, 16)} UTC</span> by {personLabel(b.people, b.run_by)}</span>
      <span>·</span><StateChip b={b} />
      <span>·</span><InputsChip status={b.inputs_now} />
      <span className="ml-auto text-slate-500" title="Report reference: cite it with the figures; the same reference always reprints the same figures">
        ref <span data-testid="report-ref">{b.report?.ref}</span></span>
      {!printing && <button type="button" className="border border-slate-400 px-2 py-0 font-sans"
        onClick={() => { flushSync(() => setPrinting(true)); window.print() }}>Print</button>}
    </div>)
  return (<>
    {printing && createPortal(<CommitteePrint b={b} a={a} statusLine={statusLine} section={section} />, document.body)}
    <div className="border border-slate-300 bg-[var(--surface)] p-3" data-testid="tea-run-report">
      {statusLine}
      <div role="tablist" className="flex gap-3 border-b border-slate-300 text-xs">
        {TABS.map(t => <button key={t} type="button" role="tab" aria-selected={tab === t} onClick={() => setTab(t)}
          className={`py-1 ${tab === t ? '-mb-px border-b-2 border-slate-900 font-semibold text-slate-900' : 'text-slate-500'}`}>{t}</button>)}
      </div>
      <div className="pt-2">{section(tab)}</div>
    </div>
  </>)
}

/** The committee print (A4): the app is hidden, this alone prints. Footer: report reference and page numbers. */
function CommitteePrint({ b, a, statusLine, section }: { b: any; a: any; statusLine: ReactNode; section: (t: Tab) => ReactNode }) {
  const ref = String(b.report?.ref ?? '').replace(/["\\]/g, '')
  return (
    <div className="tea-committee-print bg-white p-0 text-black" data-testid="committee-print">
      <style>{`
        .tea-committee-print { display: none; }
        @media print {
          body > #root { display: none !important; }
          .tea-committee-print { display: block; }
          @page { size: A4; margin: 16mm 14mm 18mm;
            @bottom-left { content: "${ref} · TEA run report"; font: 8px ui-monospace, monospace; color: #475569; }
            @bottom-right { content: "Page " counter(page) " of " counter(pages); font: 8px ui-monospace, monospace; color: #475569; } }
          .tea-committee-print tr, .tea-committee-print figure { break-inside: avoid; }
          .tea-committee-print thead { display: table-header-group; }
          .tea-committee-print .tea-print-section { break-before: page; }
          .tea-committee-print .max-h-96, .tea-committee-print .max-h-64 { max-height: none !important; overflow: visible !important; }
        }`}</style>
      <h1 className="text-sm font-semibold">TEA run report · {b.project_name ?? b.project_id} · {b.claim_id}</h1>
      {statusLine}
      {TABS.map((t, i) => (
        <section key={t} className={i ? 'tea-print-section pt-2' : 'pt-2'}>
          <h2 className="mb-1 text-xs font-semibold uppercase tracking-wide">{i + 1}. {PRINT_TITLES[t]}</h2>
          {section(t)}
        </section>))}
      <section className="tea-print-section pt-2">
        <h2 className="mb-1 text-xs font-semibold uppercase tracking-wide">{TABS.length + 1}. Basis of preparation</h2>
        <BasisOfPreparation b={b} a={a} />
      </section>
    </div>
  )
}
