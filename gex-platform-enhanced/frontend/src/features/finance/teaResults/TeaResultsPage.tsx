// Screen: the TEA results of one run (India demo v4, Phase 2; structure from the reference page
// demo/india_h2_meoh/inputs/TEA_Results_Operator_and_Committee_1.html, colours and type from the GEX tokens).
//
// Operator view and committee report of ONE results object (./api.ts). Nothing is recomputed: a figure no engine
// computed says so. D3 (JML, 29 Nov 2026): the result is stated against the owner's rate as facts; no verdict tag.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { useSelectedProject } from '@/contexts/ProjectContext'
import { formatTime } from '../teaDisplay'
import { InputsChip } from '../TeaRunReport'
import { breakdown, personOf, results, teaResultsPath, useConsolidated, useTeaResults, type TeaResults } from './api'
import { CapitalTab, CashTab, M, NotComputed, OperatingTab, Rows, SensitivityTab, SummaryTab } from './sections'
import { CommitteeReport } from './CommitteeReport'

const TABS = ['Summary', 'Capital and funding', 'Operating cost and revenue', 'Cash flow and returns', 'Sensitivity'] as const
type Tab = typeof TABS[number]
const n = (v: number | null | undefined, d = 2) =>
  v == null || !Number.isFinite(Number(v)) ? '—' : Number(v).toLocaleString('en-GB', { minimumFractionDigits: d, maximumFractionDigits: d })
const pct = (v: number | null | undefined, d = 1) => (v == null ? '—' : `${n(Number(v) * 100, d)} %`)

export function caseTitle(r: TeaResults) {
  const id = r.version?.identity
  return id ? `${id.case_name} (v${id.version_number})` : `TEA run ${r.run?.claim_id}`
}

function Metric({ label, value, unit, sub, testId }: { label: string; value: string; unit?: string; sub: React.ReactNode; testId: string }) {
  return (
    <div className="border-t border-slate-200 px-5 py-4 md:border-l md:border-t-0 first:md:border-l-0" data-testid={testId}>
      <div className="text-[12px] font-semibold text-slate-600">{label}</div>
      {/* the app maps any "tabular-" class to the mono face (index.css); the headline figures stay in Inria Sans */}
      <div className="mt-1 text-[28px] font-semibold leading-tight text-slate-900" style={{ fontVariantNumeric: 'tabular-nums' }}>
        {value}{unit && <span className="ml-1 text-[12px] font-normal text-slate-500">{unit}</span>}</div>
      <div className="mt-1 text-[12px] text-slate-600">{sub}</div>
    </div>
  )
}

/** The decision strip: the statement and four figures, each as the records hold it. */
export function DecisionStrip({ r }: { r: TeaResults }) {
  const ccy = r.currency, res = results(r), cp = res.cash_profile, ref = r.reference_price, lcop = r.run?.lcop
  const rateTxt = pct(r.rate.value)
  const whose = r.rate.basis === 'STATED' ? "the owner's stated rate" : 'the derived project hurdle'
  const gap = ref && lcop != null ? lcop - ref.value : null
  const life = res.timing?.operating_life_years
  return (
    <section className="rounded border border-slate-200 bg-white" data-testid="decision-strip">
      <p className="px-5 py-4 text-[14px] leading-6 text-slate-800" data-testid="statement">{r.statement}</p>
      <div className="grid border-t border-slate-200 md:grid-cols-4">
        <Metric testId="metric-lcop" label="Levelised cost" value={n(lcop)} unit={`${ccy}/kg`}
          sub={ref ? <>{ref.kind[0].toUpperCase() + ref.kind.slice(1)} {n(ref.value)} · {gap! >= 0 ? 'above' : 'below'} it by <b>{n(Math.abs(gap!))}</b></>
            : 'No selling price stated'} />
        {r.version ? <>
          <Metric testId="metric-npv" label={`Net present value at ${rateTxt}`} value={M(res.npv_unlevered_eur)} unit={`M ${ccy}`}
            sub={<>{whose[0].toUpperCase() + whose.slice(1)}{life ? ` · ${life} years` : ''}</>} />
          <Metric testId="metric-irr" label="Unlevered IRR" value={res.unlevered_irr == null ? 'Not defined' : n(res.unlevered_irr * 100)}
            unit={res.unlevered_irr == null ? undefined : '%'}
            sub={res.unlevered_irr == null ? 'No rate makes the NPV zero for these cash flows'
              : <>Against {rateTxt}: {n((res.unlevered_irr - (r.rate.value ?? 0)) * 1e4, 0)} bps</>} />
          <Metric testId="metric-recovery" label="Capital recovery, discounted"
            value={!cp ? 'Not computed' : cp.payback_discounted_years == null ? 'Not reached' : n(cp.payback_discounted_years, 1)}
            unit={cp?.payback_discounted_years != null ? 'years' : undefined}
            sub={!cp ? 'Not computed by this run' : cp.payback_undiscounted_years == null
              ? `Undiscounted: not reached within ${life ?? 'the'} years`
              : `Undiscounted ${n(cp.payback_undiscounted_years, 1)} years`} />
        </> : <div className="col-span-3 px-5 py-4"><NotComputed what="NPV, IRR and capital recovery" why={r.version_note ?? undefined} /></div>}
      </div>
    </section>
  )
}

function Header({ r, view, setView }: { r: TeaResults; view: string; setView: (v: 'operator' | 'committee') => void }) {
  const run = r.run
  const exportData = () => {
    const blob = new Blob([JSON.stringify(r, null, 2)], { type: 'application/json' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = `${run?.report?.ref ?? run?.claim_id}.json`
    a.click()
    URL.revokeObjectURL(a.href)
  }
  return (
    <header className="border-b border-slate-200 bg-white px-6 pb-4 pt-5 print:hidden" data-testid="results-header">
      <div className="text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-500">Techno-economic assessment · Results</div>
      <h1 className="mt-1 text-[24px] font-semibold text-slate-900">{r.project.project_name ?? r.project.project_id} · {caseTitle(r)}</h1>
      <div className="mt-1 flex flex-wrap gap-x-5 gap-y-1 text-[12px] text-slate-600" data-testid="results-meta">
        <span>Project <span className="font-mono text-slate-900">{r.project.project_id}</span></span>
        <span>Run <span className="font-mono text-slate-900">{run?.report?.ref ?? run?.claim_id}</span></span>
        <span>Evaluated <b className="text-slate-900">{formatTime(run?.created_at)}</b></span>
        <span>Currency <b className="text-slate-900" data-testid="results-currency">{r.currency}</b></span>
        <span>Prepared by <b className="text-slate-900">{personOf(r, run?.run_by)}</b></span>
        <span>Engine <b className="text-slate-900">{run?.engine} {run?.engine_version}</b></span>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <InputsChip status={run?.inputs_now} />
        <div className="inline-flex overflow-hidden rounded border border-slate-300 text-[13px]">
          {(['operator', 'committee'] as const).map(v => (
            <button key={v} type="button" onClick={() => setView(v)}
              className={`px-3 py-1.5 ${view === v ? 'bg-[#0f3f3b] text-white' : 'bg-white text-slate-700'}`}>
              {v === 'operator' ? 'Operator view' : 'Committee report'}</button>))}
        </div>
        <button type="button" className="rounded border border-slate-300 px-3 py-1.5 text-[13px]" onClick={() => window.print()}>Print / PDF</button>
        <button type="button" className="rounded border border-slate-300 px-3 py-1.5 text-[13px]" onClick={exportData}>Export data</button>
      </div>
    </header>
  )
}

function Segments({ r, consolidated, onPick }: { r: TeaResults; consolidated: boolean; onPick: (pid: string, cons: boolean) => void }) {
  if (!r.segments.length) return null
  return (
    <div className="flex flex-wrap items-center gap-2 text-[13px] print:hidden" data-testid="segments">
      <span className="text-slate-500">Segment</span>
      {r.segments.map(s => {
        const on = s.role === 'CONSOLIDATED' ? consolidated : s.current && !consolidated
        return <button key={s.role + s.project_id} type="button" onClick={() => onPick(s.project_id, s.role === 'CONSOLIDATED')}
          className={`rounded-full border px-3 py-1 ${on ? 'border-[#0f766e] bg-[#ccfbf1] text-[#115e59]' : 'border-slate-300 text-slate-700'}`}>
          {s.role === 'PARENT' ? `Parent · ${s.project_name}` : s.role === 'SUBPROJECT' ? `Subproject · ${s.project_name}` : 'Consolidated'}</button>
      })}
    </div>
  )
}

/** The consolidated view: the published cases added, the internal transfer shown and taken out (PF engine metrics). */
function ConsolidatedPanel({ r }: { r: TeaResults }) {
  const parent = r.segments.find(s => s.role === 'PARENT')?.project_id ?? null
  const q = useConsolidated(parent, true)
  const runs = r.segments.filter(s => s.role !== 'CONSOLIDATED')
  if (q.isLoading) return <p className="text-[13px] text-slate-600">Adding the published cases…</p>
  if (q.error) return <NotComputed what="Consolidated view" why={(q.error as Error).message} />
  const c = q.data, ccy = c.currency ?? r.currency, m = c.consolidated_returns
  return (
    <section className="space-y-4 rounded border border-slate-200 bg-white p-5" data-testid="consolidated">
      <p className="text-[13px] text-slate-700">{c.basis}</p>
      <div className="grid md:grid-cols-3">
        <div className="px-4" data-testid="consolidated-npv"><div className="text-[12px] font-semibold text-slate-600">Net present value at {pct(m?.rate)}</div>
          <div className="text-[24px] font-semibold" style={{ fontVariantNumeric: 'tabular-nums' }}>{M(m?.npv)} <span className="text-[12px] font-normal text-slate-500">M {ccy}</span></div>
          <div className="text-[12px] text-slate-600">{c.rate_basis}</div></div>
        <div className="px-4"><div className="text-[12px] font-semibold text-slate-600">Unlevered IRR</div>
          <div className="text-[24px] font-semibold" style={{ fontVariantNumeric: 'tabular-nums' }}>{m?.irr == null ? 'Not defined' : `${n(m.irr * 100)} %`}</div></div>
        <div className="px-4"><div className="text-[12px] font-semibold text-slate-600">Capital recovery, undiscounted</div>
          <div className="text-[24px] font-semibold" style={{ fontVariantNumeric: 'tabular-nums' }}>{m?.payback_years == null ? 'Not reached' : `${n(m.payback_years, 1)} yr`}</div></div>
      </div>
      <Rows rows={c.segments.map((s: any) => [`${s.project_name}: ${s.case_name} v${s.version_number}`, M(s.npv_unlevered_eur),
        `NPV, M ${ccy} · IRR ${s.unlevered_irr == null ? 'not defined' : pct(s.unlevered_irr, 2)}`])} />
      <table className="w-full text-[12px]" data-testid="consolidated-years">
        <thead><tr className="border-b border-slate-400 text-left text-[10px] uppercase tracking-wide text-slate-500"><th className="py-1">Year</th>
          {c.segments.map((s: any) => <th key={s.project_id} className="text-right">{s.project_name} revenue</th>)}
          <th className="text-right">Internal transfer eliminated</th><th className="text-right">Consolidated revenue</th><th className="text-right">Consolidated EBITDA</th></tr></thead>
        <tbody>{(c.years ?? []).slice(0, 8).map((y: any) => (
          <tr key={y.year} className="border-b border-slate-100"><td className="py-1">{y.year}</td>
            {c.segments.map((s: any) => <td key={s.project_id} className="text-right font-mono">{M(y[s.project_id]?.revenue)}</td>)}
            <td className="text-right font-mono">{y.elimination_eur == null ? 'no transfer price stated' : M(y.elimination_eur)}</td>
            <td className="text-right font-mono">{M(y.consolidated?.revenue)}</td><td className="text-right font-mono">{M(y.consolidated?.ebitda)}</td></tr>))}</tbody>
      </table>
      <NotComputed what="Consolidated levelised cost" why={r.not_computed.consolidated_levelised_cost + ` Each segment: ${runs.map(s => s.project_name).join(', ')}.`} />
    </section>
  )
}

export function TeaResultsView({ r, initialView = 'operator' }: { r: TeaResults; initialView?: 'operator' | 'committee' }) {
  const [view, setView] = useState<'operator' | 'committee'>(initialView)
  const [tab, setTab] = useState<Tab>('Summary')
  const [consolidated, setConsolidated] = useState(false)
  const [, setParams] = useSearchParams()
  const pickSegment = (pid: string, cons: boolean) => {
    setConsolidated(cons)
    if (!cons && pid !== r.project.project_id) setParams({ project: pid })
  }
  return (
    <div className="min-h-full bg-[#f1f5f9] print:bg-white" data-testid="tea-results">
      <Header r={r} view={view} setView={setView} />
      {view === 'committee' ? <CommitteeReport r={r} /> : (
        <main className="mx-auto max-w-[1360px] space-y-4 px-6 py-5">
          <Segments r={r} consolidated={consolidated} onPick={pickSegment} />
          {consolidated ? <ConsolidatedPanel r={r} /> : <>
            <DecisionStrip r={r} />
            <section className="rounded border border-slate-200 bg-white">
              <nav className="flex flex-wrap gap-1 border-b border-slate-200 px-3" role="tablist">
                {TABS.map(t => (
                  <button key={t} type="button" role="tab" aria-selected={tab === t} onClick={() => setTab(t)}
                    className={`px-3 py-3 text-[13px] ${tab === t ? 'border-b-2 border-[#0f766e] font-semibold text-slate-900' : 'text-slate-600'}`}>{t}</button>))}
              </nav>
              <div className="p-5">
                {tab === 'Summary' && <SummaryTab r={r} />}
                {tab === 'Capital and funding' && <CapitalTab r={r} />}
                {tab === 'Operating cost and revenue' && <OperatingTab r={r} />}
                {tab === 'Cash flow and returns' && <CashTab r={r} />}
                {tab === 'Sensitivity' && <SensitivityTab r={r} />}
              </div>
            </section>
            <p className="text-[11px] text-slate-500">TEA {r.run?.engine} {r.run?.engine_version}, pre-tax and unfinanced; returns from the PF engine
              ({r.version ? `${caseTitle(r)}, published ${formatTime(r.version.identity?.published_at)}` : 'no returns version'}). Every figure is stored with its
              record; nothing on this page is recomputed. {breakdown(r).note ?? ''}</p>
          </>}
        </main>)}
    </div>
  )
}

/** Route: /finance/tea-results?project=&claim=&version=&view=committee */
export function TeaResultsPage() {
  const [params] = useSearchParams()
  const { selectedProjectId } = useSelectedProject()
  const navigate = useNavigate()
  const project = params.get('project') || (selectedProjectId && selectedProjectId !== 'all' ? selectedProjectId : null)
  const q = useTeaResults(project, params.get('claim'), params.get('version'))
  if (!project) return <p className="p-6 text-sm">Choose a project.</p>
  if (q.isLoading) return <p className="p-6 text-sm text-slate-600">Reading the run and its records…</p>
  if (q.error) return (
    <div className="p-6 text-sm"><p>{(q.error as Error).message}</p>
      <button type="button" className="mt-2 underline" onClick={() => navigate('/finance/calculation-chain')}>Back to the calculation chain</button></div>)
  return <TeaResultsView key={teaResultsPath(project, params.get('claim'), params.get('version'))} r={q.data!}
    initialView={params.get('view') === 'committee' ? 'committee' : 'operator'} />
}
