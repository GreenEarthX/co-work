// Screen: Capital stack screen (/capital-stack, /finance/capital-stack)
/**
 * Capital Stack — sources and uses of the project, read from the calculation chain only (JML, 24 Nov 2026).
 *
 * What a lender sees: the published returns version's stored sources and uses. What the owner also sees:
 * its financing cases on the chain, each with one standing. Nothing here is computed or assumed: no
 * blended WACC, no CAPEX layers, no gap against the project record's CAPEX. The previous screen
 * (hand-modelled tranches, derived WACC and DSCR) is in _claude_backups/2026-11-24_financing_one_source/.
 */
import { ccyOf, millionsLabel } from '@/lib/money'
import { Link } from 'react-router-dom'
import { Layers } from 'lucide-react'
import { CapitalLadder } from '@/features/capital/CapitalLadder'
import { useSelectedProject } from '@/contexts/ProjectContext'
import { useVisibleProjects } from '@/hooks/useVisibleProjects'
import { th, thr, td, tdr, tdt, foot, label } from '@/lib/houseStyle'
import { eurM, pct, useFinancingView, type Published } from './financingView'
import { ConstructionTable, NothingPublished, PublishedStatus, RemainingAssumptions, WorkingCases } from './FinancingPanels'

function SourcesAndUses({ p }: { p: Published }) {
  const f = p.figures
  const tea = p.source_versions?.tea_base_case?.claim_id
  const uses: [string, number | undefined, string][] = [
    ['Fixed capital (FCI)', f.fci_eur, tea ? `TEA ${tea}` : 'the version'],
    ['Interest during construction', f.idc_eur, 'PF engine, stored with the version'],
  ]
  const sources: [string, number | undefined, string][] = [
    ['Senior debt', f.debt_eur, `financing case${p.terms.interest_rate != null ? `, ${pct(p.terms.interest_rate)}` : ''}${p.terms.debt_tenor_years != null ? `, ${p.terms.debt_tenor_years} yr` : ''}`],
    ['Grant', f.grant_eur, 'financing case'],
    ['Equity at FID', f.equity_at_fid_eur, 'PF engine, stored with the version'],
  ]
  const sum = (rows: typeof uses) => rows.every(r => r[1] != null) ? rows.reduce((a, r) => a + (r[1] as number), 0) : null
  const block = (title: string, rows: typeof uses) => (
    <table className="w-full text-xs">
      <thead><tr><th className={th}>{title}</th><th className={thr}>{millionsLabel(ccyOf(p))}</th><th className={th}>Source</th></tr></thead>
      <tbody>{rows.map(([n, v, s]) => <tr key={n}><td className={td}>{n}</td><td className={tdr}>{eurM(v)}</td><td className={td}>{s}</td></tr>)}
        <tr><td className={tdt}>Total</td><td className={`${tdr} ${tdt}`}>{eurM(sum(rows))}</td><td className={tdt} /></tr></tbody>
    </table>
  )
  return (
    <section data-testid="sources-and-uses">
      <div className={label}>Sources and uses, as published</div>
      <div className="grid gap-3 md:grid-cols-2">{block('Uses', uses)}{block('Sources', sources)}</div>
      <p className={foot}>Totals add the stored rows; a missing row leaves the total blank. {p.withheld.length ? `Withheld from you: ${p.withheld.join('; ')}.` : ''}</p>
    </section>
  )
}

export function CapitalStack() {
  const { selectedProjectId } = useSelectedProject()
  const { projects } = useVisibleProjects()
  const project = projects.find(p => p.id === selectedProjectId)
  const q = useFinancingView(selectedProjectId)
  const v = q.data

  return (
    <div className="mx-auto max-w-6xl space-y-2 pb-8">
      <header className="flex items-baseline justify-between border-b border-slate-400 pb-1">
        <h1 className="flex items-center gap-2 text-[13px] font-semibold"><Layers className="h-4 w-4" />Capital Stack — {project?.name ?? 'select a project'}</h1>
        <Link className="text-xs underline" to="/finance/debt-waterfall">Debt waterfall</Link>
      </header>
      {!selectedProjectId || selectedProjectId === 'all' ? <p className={foot}>Select one project.</p>
        : q.isLoading ? <p className={foot}>Reading the financing view…</p>
        : q.error ? <p className="text-sm text-red-700">{(q.error as Error).message}</p>
        : v && <>
          <CapitalLadder projectId={selectedProjectId} />
          {v.published ? <>
            <PublishedStatus p={v.published} people={v.people} />
            <SourcesAndUses p={v.published} />
            <ConstructionTable p={v.published} />
            <RemainingAssumptions p={v.published} />
          </> : <NothingPublished view={v} />}
          {v.working_cases && <WorkingCases cases={v.working_cases} people={v.people} />}
        </>}
    </div>
  )
}
