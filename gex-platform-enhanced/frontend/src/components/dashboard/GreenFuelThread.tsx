// Screen: Shared component — Main dashboard screen
/**
 * GreenFuelThread — each visible project's maturity and its recorded trail.
 *
 * The bar and badge read the project's gate readout (server-side gate engine).
 * The trail lists events the platform RECORDED for the project: the append-only
 * evidence ledger (`evidence_events`, PostgreSQL, FORCED RLS) served by
 * GET /bankability/evidence/events. Each line shows the actor and the time
 * exactly as recorded. Nothing here names a person, a company or a date of its
 * own: where no event is recorded the screen says "No recorded event".
 *
 * Who may read a project's trail is the database's decision (RLS), not this
 * component's. Before 2026-11-25 this file built the trail from gate
 * percentages with hard-coded personas and quarters; none of it was recorded.
 */

import { useMemo } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQueries } from '@tanstack/react-query'
import {
  ChevronRight, Zap, ShieldCheck, FileCheck2,
  PackageCheck, Truck, Award,
} from 'lucide-react'
import { type CustomerProject } from '@/data/customerProjects'
import { useUserRole } from '@/contexts/UserRoleContext'
import { bankabilityAPI, type EvidenceEvent } from '@/api'
import { formatTime } from '@/features/finance/teaDisplay'

// ═══════════════════════════════════════════════════════════════
// TYPES
// ═══════════════════════════════════════════════════════════════

/** Entropy level for the maturity visualization */
type EntropyLevel = 'high' | 'medium' | 'low' | 'settled'

/** How many recorded events each project card shows (newest first). */
const EVENTS_SHOWN = 5

// ═══════════════════════════════════════════════════════════════
// RECORDED EVENTS — what the evidence ledger holds, as it holds it
// ═══════════════════════════════════════════════════════════════

/** What changed in one evidence event, in the ledger's own terms. */
export function describeEvidenceEvent(e: EvidenceEvent): string {
  const changes: string[] = []
  if (e.old_status !== e.new_status) changes.push(`${e.old_status ?? 'none'} → ${e.new_status}`)
  if ((e.old_maturity ?? null) !== (e.new_maturity ?? null) && (e.old_maturity || e.new_maturity))
    changes.push(`maturity ${e.old_maturity ?? 'none'} → ${e.new_maturity ?? 'none'}`)
  if ((e.old_assignee ?? null) !== (e.new_assignee ?? null) && (e.old_assignee || e.new_assignee))
    changes.push(e.new_assignee ? `assigned to ${e.new_assignee}` : 'unassigned')
  if ((e.old_due_date ?? null) !== (e.new_due_date ?? null) && (e.old_due_date || e.new_due_date))
    changes.push(e.new_due_date ? `due ${e.new_due_date}` : 'due date removed')
  if (changes.length === 0) changes.push(e.new_status)
  return `${e.evidence_key}: ${changes.join(', ')}`
}

/** The recorded time. With an offset it is shown in local time; without one it
 *  is shown verbatim and says so, never given a zone it did not record. */
export function recordedTime(at: string | null | undefined): string {
  if (!at) return 'time not recorded'
  const shown = formatTime(at)
  return shown === 'time not recorded' ? `${at} (no time zone recorded)` : shown
}

function deriveEntropy(project: CustomerProject): { level: EntropyLevel; pct: number } {
  const c = project.bankability.overall_completion
  if (c >= 85) return { level: 'settled', pct: c }
  if (c >= 65) return { level: 'low', pct: c }
  if (c >= 40) return { level: 'medium', pct: c }
  return { level: 'high', pct: c }
}

// ═══════════════════════════════════════════════════════════════
// PHASE INDICATOR — the entropy-to-crystal visual
// ═══════════════════════════════════════════════════════════════

const ENTROPY_STYLES: Record<EntropyLevel, { bg: string; border: string; label: string; icon: typeof Zap }> = {
  high:    { bg: 'bg-amber-50', border: 'border-amber-200', label: 'High Entropy', icon: Zap },
  medium:  { bg: 'bg-blue-50',  border: 'border-blue-200',  label: 'Crystallizing', icon: ShieldCheck },
  low:     { bg: 'bg-emerald-50', border: 'border-emerald-200', label: 'Low Entropy', icon: PackageCheck },
  settled: { bg: 'bg-gray-50',  border: 'border-gray-300',  label: 'Settled Asset', icon: Award },
}

function EntropyBadge({ level, pct }: { level: EntropyLevel; pct: number }) {
  const s = ENTROPY_STYLES[level]
  const Icon = s.icon
  return (
    <div className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-bold ${s.bg} ${s.border} border`}>
      <Icon size={12} className="opacity-70" />
      {s.label} · {pct}%
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════
// CRYSTALLIZATION BAR — the 3-phase maturity gradient
// ═══════════════════════════════════════════════════════════════

function CrystallizationBar({ project }: { project: CustomerProject }) {
  const gates = project.bankability.gates
  // Phase 1 score: avg of engineering gates (G0, G1, G5)
  const engGates = gates.filter(g => ['G0_SITE_RIGHTS', 'G1_GRID_UTILITIES', 'G5_EPC_RISK_PRICED'].includes(g.id))
  const phase1 = engGates.length > 0
    ? Math.round(engGates.reduce((s, g) => s + g.completion_pct, 0) / engGates.length)
    : 0

  // Phase 2 score: avg of finance gates (G4, G8)
  const finGates = gates.filter(g => ['G4_OFFTAKE_BANKABLE', 'G8_AUDIT_GRADE_MODEL'].includes(g.id))
  const phase2 = finGates.length > 0
    ? Math.round(finGates.reduce((s, g) => s + g.completion_pct, 0) / finGates.length)
    : 0

  // Phase 3: overall > 70% = settled
  const phase3 = project.bankability.overall_completion >= 70 ? 100 : Math.max(0, (project.bankability.overall_completion - 50) * 5)

  return (
    <div className="flex items-center gap-0.5 h-2.5 w-full">
      {/* Phase 1: amber/warm = high entropy */}
      <div className="h-full rounded-l-full bg-gray-100 flex-1 overflow-hidden" title={`Engineering: ${phase1}%`}>
        <div
          className="h-full rounded-l-full transition-all duration-700"
          style={{ width: `${phase1}%`, background: 'linear-gradient(90deg, #f59e0b, #fbbf24)' }}
        />
      </div>
      {/* Phase 2: blue = crystallizing */}
      <div className="h-full bg-gray-100 flex-1 overflow-hidden" title={`Finance: ${phase2}%`}>
        <div
          className="h-full transition-all duration-700"
          style={{ width: `${phase2}%`, background: 'linear-gradient(90deg, #3b82f6, #60a5fa)' }}
        />
      </div>
      {/* Phase 3: teal = low entropy / settled */}
      <div className="h-full rounded-r-full bg-gray-100 flex-1 overflow-hidden" title={`Settlement: ${phase3}%`}>
        <div
          className="h-full rounded-r-full transition-all duration-700"
          style={{ width: `${phase3}%`, background: 'linear-gradient(90deg, #0ea5a0, #14b8a6)' }}
        />
      </div>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════
// RECORDED EVENT LIST
// ═══════════════════════════════════════════════════════════════

type TrailState =
  | { kind: 'loading' }
  | { kind: 'unavailable' }
  | { kind: 'events'; events: EvidenceEvent[]; total: number }

function RecordedTrail({ state, navigate }: { state: TrailState; navigate: (path: string) => void }) {
  if (state.kind === 'loading') {
    return <div className="text-[11px] text-gray-400 pl-3 py-1.5">Reading recorded events…</div>
  }
  if (state.kind === 'unavailable') {
    return <div className="text-[11px] text-gray-500 pl-3 py-1.5">Recorded events could not be read.</div>
  }
  if (state.events.length === 0) {
    return <div className="text-[11px] text-gray-500 pl-3 py-1.5">No recorded event</div>
  }
  return (
    <>
      {state.events.map((e, i) => (
        <button
          key={`${e.evidence_key}-${e.at}-${i}`}
          className="w-full text-left border-l-3 border-l-gray-300 pl-3 py-1.5 hover:bg-gray-50 rounded-r transition-colors"
          onClick={() => navigate('/stage-gates')}
        >
          <div className="flex items-start gap-2">
            <FileCheck2 size={13} className="mt-0.5 text-gray-400 shrink-0" />
            <div className="flex-1 min-w-0">
              <div className="text-xs font-semibold text-gray-900 truncate">{describeEvidenceEvent(e)}</div>
              <div className="text-[10px] text-gray-400 truncate">
                {e.actor} · {recordedTime(e.at)} · evidence ledger
              </div>
            </div>
          </div>
        </button>
      ))}
      {state.total > state.events.length && (
        <div className="text-[10px] text-gray-400 pl-3 pt-1">
          {state.total - state.events.length} earlier recorded events on Gates &amp; Evidence
        </div>
      )}
    </>
  )
}

// ═══════════════════════════════════════════════════════════════
// GATEKEEPER VIEW — gate readout and recorded-event count
// ═══════════════════════════════════════════════════════════════

function GatekeeperSummary({ project, state }: { project: CustomerProject; state: TrailState }) {
  const signedGates = project.bankability.gates.filter(g => g.is_complete).length
  const totalGates = project.bankability.gates.length

  return (
    <div className="mt-3 px-3 py-2.5 bg-gray-50 rounded-lg border border-gray-100">
      <div className="flex items-center justify-between mb-2">
        <div className="text-xs font-bold text-gray-500 uppercase tracking-wide flex items-center gap-1.5">
          <FileCheck2 size={12} />
          Provenance Chain
        </div>
        <div className="text-xs text-gray-400">
          {signedGates}/{totalGates} gates verified
        </div>
      </div>
      <div className="flex gap-1">
        {project.bankability.gates.map(g => (
          <div
            key={g.id}
            className={`h-1.5 flex-1 rounded-full ${g.is_complete ? 'bg-teal-500' : g.completion_pct > 0 ? 'bg-blue-300' : 'bg-gray-200'}`}
            title={`${g.name}: ${g.completion_pct}%`}
          />
        ))}
      </div>
      <div className="mt-2 text-[10px] text-gray-400">
        {state.kind === 'events'
          ? `${state.total} recorded evidence events`
          : state.kind === 'loading' ? 'Reading recorded events…' : 'Recorded events could not be read'}
        {' · '}{project.bankability.unlocked_capital.length} capital lines unlocked
      </div>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════
// TRANSFORMATION BADGE — shows molecule conversion
// ═══════════════════════════════════════════════════════════════

function TransformationBadge({ from, to }: { from: string; to: string }) {
  return (
    <div className="inline-flex items-center gap-1 px-2 py-0.5 bg-violet-50 border border-violet-200 rounded text-[10px] font-bold text-violet-700">
      {from} <Truck size={10} /> {to}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════
// MAIN COMPONENT
// ═══════════════════════════════════════════════════════════════

interface Props {
  projects: CustomerProject[]
}

export function GreenFuelThread({ projects }: Props) {
  const navigate = useNavigate()
  const { role } = useUserRole()

  const trails = useQueries({
    queries: projects.map(p => ({
      queryKey: ['evidence-events', p.id],
      queryFn: () => bankabilityAPI.listEvidenceEvents(p.id),
      staleTime: 60_000,
      retry: false,
    })),
  })

  const threads = useMemo(() => projects.map((project, i) => {
    const { level, pct } = deriveEntropy(project)
    const q = trails[i]
    const state: TrailState = !q || q.isLoading
      ? { kind: 'loading' }
      : q.isError || !Array.isArray(q.data?.events)
        ? { kind: 'unavailable' }
        : { kind: 'events', events: q.data!.events.slice(0, EVENTS_SHOWN), total: q.data!.events.length }

    // Detect molecule transformation potential (prosumer)
    const transformation = project.molecule === 'e-Methanol'
      ? 'e-Methanol → SAF'
      : project.molecule === 'H2'
        ? 'H2 → e-Methanol / NH3'
        : undefined

    return { project, entropy: level, entropyPct: pct, state, transformation }
  }), [projects, trails])

  const isGatekeeper = role.service_type === 'BANK' || role.service_type === 'INSURER'

  if (threads.length === 0) return null

  return (
    <div className="space-y-4">
      {/* Section header */}
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-sm font-bold text-gray-900 uppercase tracking-wide">
            {isGatekeeper ? 'Provenance & Maturity' : 'Green Fuel Thread'}
          </h3>
          <p className="text-xs text-gray-400 mt-0.5">
            Gate readout and the project's recorded evidence events
          </p>
        </div>
        <div className="flex items-center gap-3 text-[10px] text-gray-400">
          <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-amber-400" /> Engineering</span>
          <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-blue-400" /> Finance</span>
          <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-teal-500" /> Settlement</span>
        </div>
      </div>

      {/* Project threads */}
      {threads.map(({ project, entropy, entropyPct, state, transformation }) => (
        <div
          key={project.id}
          className="bg-white rounded-xl border border-gray-200 overflow-hidden"
        >
          {/* Thread header */}
          <div className="px-4 py-3 flex items-center justify-between border-b border-gray-50">
            <div className="flex items-center gap-3 min-w-0">
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-sm font-bold text-gray-900 truncate">{project.name}</span>
                  <span className="text-xs text-gray-400">{project.molecule}</span>
                  {transformation && <TransformationBadge from={transformation.split(' → ')[0]} to={transformation.split(' → ')[1]} />}
                </div>
                <div className="text-[11px] text-gray-400 mt-0.5">
                  {project.location} · {project.capacity_mtpd} MTPD · {project.status}
                </div>
              </div>
            </div>
            <div className="flex items-center gap-3 shrink-0">
              <EntropyBadge level={entropy} pct={entropyPct} />
              <button
                onClick={() => navigate(`/projects?name=${encodeURIComponent(project.name)}`)}
                className="p-1.5 hover:bg-gray-100 rounded-lg"
              >
                <ChevronRight size={16} className="text-gray-400" />
              </button>
            </div>
          </div>

          {/* Crystallization bar */}
          <div className="px-4 pt-3">
            <CrystallizationBar project={project} />
            <div className="flex justify-between text-[10px] text-gray-300 mt-1 px-0.5">
              <span>Engineering</span>
              <span>Finance & Insurance</span>
              <span>Settlement</span>
            </div>
          </div>

          {/* Recorded events, newest first */}
          <div className="px-4 py-3 space-y-0.5">
            <RecordedTrail state={state} navigate={navigate} />
          </div>

          {/* Gatekeeper provenance summary (bankers & insurers only) */}
          {isGatekeeper && (
            <div className="px-4 pb-3">
              <GatekeeperSummary project={project} state={state} />
            </div>
          )}
        </div>
      ))}
    </div>
  )
}
