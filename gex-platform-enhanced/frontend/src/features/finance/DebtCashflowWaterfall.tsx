// Screen: Debt Cashflow & Waterfall screen (/finance/debt-waterfall)
/**
 * Debt service of the published returns version, read from the calculation chain only (JML, 24 Nov 2026).
 *
 * CFADS, debt service, DSCR and LLCR are the PF engine's, stored with the version when it was published.
 * This screen computes nothing and assumes nothing: the previous one built an "illustrative" case from the
 * project record's CAPEX (or EUR 560 M) with fixed ratios; it is in
 * _claude_backups/2026-11-24_financing_one_source/. Reserve accounts (DSRA, MRA) and a cash sweep are not
 * modelled by the engine, so nothing is shown for them.
 */
import { ccyOf, millionsLabel } from '@/lib/money'
import { Link } from 'react-router-dom'
import { useSelectedProject } from '@/contexts/ProjectContext'
import { useVisibleProjects } from '@/hooks/useVisibleProjects'
import { th, thr, td, tdr, foot, label } from '@/lib/houseStyle'
import { DebtMetricsPanel } from './ReturnsDetail'
import { eurM, useFinancingView, type Published } from './financingView'
import { ConstructionTable, NothingPublished, PublishedStatus, WorkingCases } from './FinancingPanels'

function DscrByYear({ p }: { p: Published }) {
  const rows = p.figures.debt_metrics?.dscr_by_year ?? []
  if (!rows.length) return <p className={foot}>The version stores no year-by-year debt service.</p>
  return (
    <section>
      <div className={label}>Debt service by operating year ({millionsLabel(ccyOf(p))}), stored with the version</div>
      <table className="w-full text-xs" data-testid="dscr-by-year">
        <thead><tr><th className={th}>Operating year</th><th className={thr}>CFADS</th><th className={thr}>Debt service</th><th className={thr}>DSCR</th></tr></thead>
        <tbody>{rows.map(r => (
          <tr key={r.operating_year}><td className={td}>{r.operating_year}</td><td className={tdr}>{eurM(r.cfads_eur)}</td>
            <td className={tdr}>{eurM(r.debt_service_eur)}</td><td className={tdr}>{r.dscr == null ? '—' : `${r.dscr.toFixed(2)}x`}</td></tr>))}</tbody>
      </table>
    </section>
  )
}

export function DebtCashflowWaterfall() {
  const { selectedProjectId } = useSelectedProject()
  const { projects } = useVisibleProjects()
  const project = projects.find(p => p.id === selectedProjectId)
  const q = useFinancingView(selectedProjectId)
  const v = q.data

  return (
    <div className="mx-auto max-w-6xl space-y-2 pb-8">
      <header className="flex items-baseline justify-between border-b border-slate-400 pb-1">
        <h1 className="text-[13px] font-semibold">Debt Cashflow &amp; Waterfall — {project?.name ?? 'select a project'}</h1>
        <Link className="text-xs underline" to="/capital-stack">Capital stack</Link>
      </header>
      {!selectedProjectId || selectedProjectId === 'all' ? <p className={foot}>Select one project.</p>
        : q.isLoading ? <p className={foot}>Reading the financing view…</p>
        : q.error ? <p className="text-sm text-red-700">{(q.error as Error).message}</p>
        : v && <>
          {v.published ? <>
            <PublishedStatus p={v.published} people={v.people} />
            <DebtMetricsPanel dm={v.published.figures.debt_metrics} />
            <DscrByYear p={v.published} />
            <ConstructionTable p={v.published} />
            <p className={foot} data-testid="not-modelled">Not modelled by the PF engine, so not shown: DSRA and maintenance
              reserve accounts, cash sweep, distribution lock-up. {v.published.figures.debt_metrics && 'basis' in v.published.figures.debt_metrics
                ? String((v.published.figures.debt_metrics as unknown as { basis: string }).basis) : ''}</p>
          </> : <NothingPublished view={v} />}
          {v.working_cases && <WorkingCases cases={v.working_cases} people={v.people} />}
        </>}
    </div>
  )
}
