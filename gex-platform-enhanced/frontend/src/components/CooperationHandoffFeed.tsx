// Screen: Shared component — Finance / cooperation screens
/**
 * CooperationHandoffFeed — the project's activity, as GET /api/v1/project-activity
 * returns it, newest first.
 *
 * Recorded events only (25 Nov 2026). The component used to carry a hand-written
 * list of events (named people, firms and dates) and showed it with no project
 * selected and whenever the read failed, as if it had been recorded. Now:
 *   no project       -> a prompt to select one
 *   read failed      -> "Activity could not be read" (never empty, never invented)
 *   empty response   -> "No recorded event"
 * Events with source 'project_truth' are computed from the project's current
 * state when the server answers, and stamped with that moment: they are labelled
 * "Derived, not recorded" and their time is shown as the time of the read.
 * A recorded event whose row carries no time arrives with timestamp null and
 * reads "No time recorded"; the server no longer stamps it with the read time.
 */
import { useEffect, useState } from 'react'
import {
  ShieldCheck, UserCheck, Zap, FileSignature, ArrowRightLeft,
  CheckCircle2, AlertTriangle, Clock, FileText,
} from 'lucide-react'
import { projectActivityAPI } from '@/api'

// ─── Types ───────────────────────────────────────────────────────────────────

type HandoffType =
  | 'INSURANCE_SIGNOFF'
  | 'OFFTAKER_DECISION'
  | 'HAZOP_EVENT'
  | 'COMMITMENT_SIGNED'
  | 'ENGINEER_TO_BANKER'
  | 'WORKFLOW_ADVANCE'
  | 'EVIDENCE_UPDATE'

type HandoffStatus = 'COMPLETED' | 'PENDING' | 'BLOCKED'

interface HandoffEvent {
  id: string
  type: HandoffType
  status: HandoffStatus
  timestamp: string | null // ISO; null when the record carries no time
  title: string
  actor: string
  actorRole: string
  target?: string          // recipient / next owner
  targetRole?: string
  projectId?: string
  projectName: string
  details: string
  knowledgeLossRisk?: 'LOW' | 'MEDIUM' | 'HIGH'
  source?: string
}

interface ApiHandoffEvent {
  id: string
  type: HandoffType
  status: HandoffStatus
  timestamp: string | null
  title: string
  actor: string
  actor_role: string
  target?: string
  target_role?: string
  project_id: string
  project_name: string
  details: string
  knowledge_loss_risk?: 'LOW' | 'MEDIUM' | 'HIGH'
  source?: string
}

/** Sources the server computes at read time rather than reads from a record. */
const DERIVED_SOURCES = new Set(['project_truth'])
export const isDerived = (e: { source?: string }) => !!e.source && DERIVED_SOURCES.has(e.source)

// ─── Helpers ──────────────────────────────────────────────────────────────────

const TYPE_CONFIG: Record<HandoffType, { Icon: React.ElementType; color: string; bg: string }> = {
  INSURANCE_SIGNOFF:    { Icon: ShieldCheck,     color: 'text-sky-700',    bg: 'bg-sky-100'    },
  OFFTAKER_DECISION:    { Icon: UserCheck,        color: 'text-emerald-700',bg: 'bg-emerald-100'},
  HAZOP_EVENT:          { Icon: Zap,              color: 'text-orange-700', bg: 'bg-orange-100' },
  COMMITMENT_SIGNED:    { Icon: FileSignature,    color: 'text-violet-700', bg: 'bg-violet-100' },
  ENGINEER_TO_BANKER:   { Icon: ArrowRightLeft,   color: 'text-indigo-700', bg: 'bg-indigo-100' },
  WORKFLOW_ADVANCE:     { Icon: CheckCircle2,     color: 'text-green-700',  bg: 'bg-green-100'  },
  EVIDENCE_UPDATE:      { Icon: FileText,         color: 'text-slate-700',  bg: 'bg-slate-100'  },
}

const STATUS_CONFIG: Record<HandoffStatus, { Icon: React.ElementType; color: string; label: string }> = {
  COMPLETED: { Icon: CheckCircle2, color: 'text-green-600', label: 'Completed' },
  PENDING:   { Icon: Clock,        color: 'text-amber-600', label: 'Pending'   },
  BLOCKED:   { Icon: AlertTriangle,color: 'text-red-600',   label: 'Blocked'   },
}

const RISK_COLORS = { LOW: 'text-green-600', MEDIUM: 'text-amber-600', HIGH: 'text-red-600' }

function formatTimestamp(iso: string | null): string {
  if (!iso) return 'No time recorded'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return `${iso} (unreadable time)`
  return d.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
}

function normalizeEvent(event: ApiHandoffEvent): HandoffEvent {
  return {
    id: event.id,
    type: event.type,
    status: event.status,
    timestamp: event.timestamp,
    title: event.title,
    actor: event.actor,
    actorRole: event.actor_role,
    target: event.target,
    targetRole: event.target_role,
    projectId: event.project_id,
    projectName: event.project_name,
    details: event.details,
    knowledgeLossRisk: event.knowledge_loss_risk,
    source: event.source,
  }
}

// ─── Main component ───────────────────────────────────────────────────────────

interface CooperationHandoffFeedProps {
  compact?: boolean
  /** Deprecated, ignored: every event returned is for `projectId`. */
  projectFilter?: string
  projectId?: string
  maxItems?: number
}

export function CooperationHandoffFeed({
  compact = false,
  projectId,
  maxItems = 20,
}: CooperationHandoffFeedProps) {
  const [typeFilter, setTypeFilter] = useState<HandoffType | 'ALL'>('ALL')
  const [events, setEvents] = useState<HandoffEvent[]>([])
  const [loading, setLoading] = useState(false)
  const [readFailed, setReadFailed] = useState(false)

  useEffect(() => {
    let cancelled = false
    setEvents([])
    setReadFailed(false)
    if (!projectId) return () => { cancelled = true }

    setLoading(true)
    projectActivityAPI
      .listForProject(projectId, { limit: Math.max(maxItems * 3, 12) })
      .then((data: { events?: ApiHandoffEvent[] }) => {
        if (cancelled) return
        setEvents((data.events || []).map(normalizeEvent))
      })
      .catch(() => {
        if (!cancelled) setReadFailed(true)
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [projectId, maxItems])

  const displayed = events
    .filter(e => typeFilter === 'ALL' || e.type === typeFilter)
    .slice(0, maxItems)

  if (!projectId) {
    return (
      <div className="rounded-xl border border-gray-200 bg-gray-50 px-4 py-6 text-sm text-gray-500">
        Select a project to see its recorded activity.
      </div>
    )
  }

  return (
    <div className="space-y-3">
      {/* Filter bar */}
      {!compact && (
        <div className="flex items-center gap-2 flex-wrap">
          <span className="text-xs font-semibold text-gray-500">Filter:</span>
          {(['ALL', 'INSURANCE_SIGNOFF', 'OFFTAKER_DECISION', 'HAZOP_EVENT', 'COMMITMENT_SIGNED', 'ENGINEER_TO_BANKER', 'WORKFLOW_ADVANCE', 'EVIDENCE_UPDATE'] as const).map(t => {
            const cfg = t !== 'ALL' ? TYPE_CONFIG[t] : null
            return (
              <button
                key={t}
                type="button"
                onClick={() => setTypeFilter(t)}
                className={`flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-semibold border transition-colors ${
                  typeFilter === t
                    ? 'bg-gray-900 text-white border-gray-900'
                    : 'bg-white text-gray-600 border-gray-200 hover:border-gray-400'
                }`}
              >
                {cfg && <cfg.Icon className="w-3 h-3" />}
                {t === 'ALL' ? 'All Events' : t.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase())}
              </button>
            )
          })}
        </div>
      )}

      {/* Event timeline */}
      <div className="space-y-2">
        {readFailed && (
          <div role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-6 text-sm text-red-700">
            Activity could not be read. Nothing is shown in its place.
          </div>
        )}

        {loading && displayed.length === 0 && (
          <div className="rounded-xl border border-gray-200 bg-gray-50 px-4 py-6 text-sm text-gray-500">
            Loading project activity…
          </div>
        )}

        {displayed.map(event => {
          const typeCfg = TYPE_CONFIG[event.type]
          const statusCfg = STATUS_CONFIG[event.status]
          const TypeIcon = typeCfg.Icon
          const StatusIcon = statusCfg.Icon
          const derived = isDerived(event)

          return (
            <div
              key={event.id}
              className={`rounded-xl border p-4 ${
                event.status === 'BLOCKED'
                  ? 'border-red-200 bg-red-50'
                  : event.status === 'PENDING'
                  ? 'border-amber-200 bg-amber-50'
                  : 'border-gray-200 bg-white'
              }`}
            >
              <div className="flex items-start gap-3">
                {/* Type icon */}
                <div className={`w-8 h-8 rounded-full flex items-center justify-center shrink-0 ${typeCfg.bg}`}>
                  <TypeIcon className={`w-4 h-4 ${typeCfg.color}`} />
                </div>

                <div className="flex-1 min-w-0">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="text-sm font-bold text-gray-900">{event.title}</span>
                        <StatusIcon className={`w-3.5 h-3.5 ${statusCfg.color}`} />
                        <span className={`text-xs font-semibold ${statusCfg.color}`}>{statusCfg.label}</span>
                        {derived && (
                          <span
                            className="text-[10px] font-semibold uppercase tracking-wide rounded px-1.5 py-0.5 bg-gray-100 text-gray-600 border border-gray-200"
                            title="Computed from the project's current state when the server answered. No record holds this event."
                          >
                            Derived, not recorded
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-2 mt-0.5">
                        <span className="text-xs text-gray-400">
                          {derived ? `Computed at read, ${formatTimestamp(event.timestamp)}` : formatTimestamp(event.timestamp)}
                        </span>
                        <span className="text-gray-300">·</span>
                        <span className="text-xs font-medium text-gray-500">{event.projectName}</span>
                      </div>
                    </div>
                  </div>

                  {/* Actor → Target */}
                  <div className="flex items-center gap-1.5 mt-2 text-xs">
                    <span className="font-semibold text-gray-800">{event.actor}</span>
                    <span className="text-gray-400 text-xs">{event.actorRole}</span>
                    {event.target && (
                      <>
                        <ArrowRightLeft className="w-3 h-3 text-gray-300 mx-1" />
                        <span className="font-semibold text-gray-800">{event.target}</span>
                        {event.targetRole && <span className="text-gray-400">{event.targetRole}</span>}
                      </>
                    )}
                  </div>

                  {/* Details */}
                  {!compact && (
                    <p className="text-xs text-gray-600 mt-1.5 leading-relaxed">{event.details}</p>
                  )}

                  {/* Knowledge loss risk */}
                  {event.knowledgeLossRisk && event.knowledgeLossRisk !== 'LOW' && (
                    <div className={`mt-2 text-xs font-semibold flex items-center gap-1 ${RISK_COLORS[event.knowledgeLossRisk]}`}>
                      <AlertTriangle className="w-3.5 h-3.5" />
                      Knowledge loss risk: {event.knowledgeLossRisk}
                    </div>
                  )}
                </div>
              </div>
            </div>
          )
        })}
      </div>

      {!loading && !readFailed && events.length === 0 && (
        <div className="text-center py-8 text-gray-400 text-sm">No recorded event</div>
      )}
      {!loading && !readFailed && events.length > 0 && displayed.length === 0 && (
        <div className="text-center py-8 text-gray-400 text-sm">No recorded event of this type.</div>
      )}
    </div>
  )
}
