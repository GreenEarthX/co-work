// Screen: Demand pipeline screen (/finance-demand)
/**
 * Sales — downstream buyers per project.
 *
 * Real data only (2026-10-25). This screen used to manufacture "demand signals":
 * each buyer's volume as a fixed fraction of nameplate × 330 days (75 %, 55 %,
 * 30 %, 15 %, 10 %), with invented price indications and expiry dates, chosen by
 * the offtake gate's completion — and a coverage % computed from those
 * inventions. Now it shows what is recorded: the buyers named for the project
 * (project_dataset demand_buyers, UNVERIFIED) and the offtake gate's real
 * completion. Volumes, prices and coverage come from offers and contracts, on
 * the matching and contracts screens.
 */

import { useState } from 'react'
import { ArrowRight, Users, Filter } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { type CustomerProject } from '@/data/customerProjects'
import { useVisibleProjects } from '@/hooks/useVisibleProjects'
import { useProjectDataset, UnverifiedBadge } from './useProjectDataset'
import { MARKET_DISCOVERY, marketDiscoveryPath, useCanOpen } from '@/lib/marketLinks'

function ProjectBuyers({ project, canOpenMarket }: { project: CustomerProject; canOpenMarket: boolean }) {
  const navigate = useNavigate()
  const ds = useProjectDataset<string[]>('demand_buyers', project.id)
  const g4 = project.bankability?.gates?.find(g => g.id === 'G4_OFFTAKE_BANKABLE')

  return (
    <div className="bg-white border border-slate-200 overflow-hidden">
      <div className="px-3 py-2 border-b border-slate-100 flex items-center justify-between gap-3">
        <div>
          <h3 className="text-sm font-bold text-slate-900">{project.name}</h3>
          <div className="flex items-center gap-2 mt-0.5 text-xs text-slate-500">
            <span className="font-bold px-2 py-0.5 bg-slate-100 text-slate-700 border border-slate-200">{project.molecule}</span>
            <span>{project.location}</span>
          </div>
        </div>
        <div className="text-right">
          <div className="text-xs text-slate-500">Offtake gate (G4)</div>
          <div className="text-sm font-bold text-slate-900">
            {g4 ? (g4.is_complete ? 'Complete' : `${g4.completion_pct}% complete`) : 'Not evaluated'}
          </div>
        </div>
      </div>
      <div className="px-3 py-2">
        {ds.loading ? (
          <p className="text-sm text-slate-400">Loading…</p>
        ) : ds.error ? (
          <p className="text-sm text-amber-700">Buyers unavailable: {ds.error}</p>
        ) : ds.data && ds.data.length > 0 ? (
          <div className="flex flex-wrap items-center gap-2">
            <UnverifiedBadge verification={ds.verification} />
            {ds.data.map(b => (
              <span key={b} className="inline-flex items-center gap-1.5 border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-semibold text-slate-800">
                <Users className="w-3.5 h-3.5 text-slate-400" /> {b}
              </span>
            ))}
          </div>
        ) : (
          <div className="flex items-center justify-between">
            {/* 113: the list is the owner's and its mandated lender's — absent can also mean not shared. */}
            <p className="text-sm text-slate-400">No buyer is recorded for this project, or the list is not shared with your company.</p>
            {canOpenMarket && <button onClick={() => navigate(marketDiscoveryPath('demand', project.molecule))}
              className="text-xs font-semibold bg-slate-900 text-white hover:bg-slate-800 px-3 py-2 transition-colors">
              Scan Buyer RFQs <ArrowRight className="w-3 h-3 inline ml-1" />
            </button>}
          </div>
        )}
      </div>
    </div>
  )
}

export function DemandPipeline() {
  const navigate = useNavigate()
  const { projects: visibleProjects } = useVisibleProjects()
  const [filterMol, setFilterMol] = useState('all')
  const molecules = [...new Set(visibleProjects.map(p => p.molecule))]
  const shown = visibleProjects.filter(p => filterMol === 'all' || p.molecule === filterMol)
  // Both buttons open the market's DEMAND side (discovery review F17: they opened Your Matches),
  // and only for a role that may open Market Discovery (a bank or a producer CFO may not).
  const canOpenMarket = useCanOpen(MARKET_DISCOVERY)

  return (
    <div className="mx-auto max-w-6xl space-y-2 px-2 py-2">
      <div className="flex items-center justify-between flex-wrap gap-3">
        <div>
          <h1 className="text-[15px] font-semibold text-slate-900">Sales</h1>
          <p className="text-sm text-slate-500 mt-1">
            Buyers named for each project, and how far its offtake gate has progressed.
            Volumes, prices and coverage come from offers and contracts.
          </p>
        </div>
        {canOpenMarket && <button
          onClick={() => navigate(marketDiscoveryPath('demand', filterMol))}
          className="inline-flex items-center gap-2 px-3 py-2 bg-slate-900 text-white text-sm font-semibold hover:bg-slate-800 transition-colors"
        >
          Review Market Bids <ArrowRight className="w-4 h-4" />
        </button>}
      </div>

      <div className="flex items-center gap-3">
        <Filter className="w-4 h-4 text-slate-400" />
        <select value={filterMol} onChange={e => setFilterMol(e.target.value)}
          className="px-3 py-1.5 border border-slate-300 text-sm bg-white">
          <option value="all">All Molecules</option>
          {molecules.map(m => <option key={m} value={m}>{m}</option>)}
        </select>
      </div>

      <div className="space-y-2">
        {shown.length === 0 && <p className="text-sm text-slate-400">No visible projects.</p>}
        {shown.map(p => <ProjectBuyers key={p.id} project={p} canOpenMarket={canOpenMarket} />)}
      </div>
    </div>
  )
}
