// The TEA results screen's one object (backend core/tea_results.py, GET /calculation-chain/{p}/tea-results).
// The screen renders this object and nothing else: no figure is computed in the browser (Phase 2 brief §2.1).
import { useQuery } from '@tanstack/react-query'
import { getAuthHeader } from '@/lib/authToken'

/* eslint-disable @typescript-eslint/no-explicit-any */
export interface CostLine {
  line_ref: string; description?: string; kind?: string; scope?: string; quantity?: number; estimate_class?: number
  price_year?: number; source?: string; as_of?: string; installed_cost_eur?: number; annual_om_eur?: number
  status_label: string
}
export interface Segment { project_id: string; role: 'PARENT' | 'SUBPROJECT' | 'CONSOLIDATED'; current: boolean; project_name?: string }
export interface TeaResults {
  project: { project_id: string; project_name?: string }
  access: 'OWNER' | 'DELEGATE' | 'APPOINTED_ENGINEER' | 'RETURNS_SHARE'
  currency: string
  run: any
  cost_basis: { version_number: number; molecule: string; status?: string; plant_boundary?: Record<string, { value: string; basis?: string }>
    lines: CostLine[]; currency: string } | null
  version: { identity: any; currency: string; results?: any; inputs?: any; disclosure?: string } | null
  version_note: string | null
  basis: { currency: string; rate: number; rate_basis?: string | null; source?: string | null; version?: number } | null
  rate: { value: number | null; basis: 'STATED' | 'DERIVED' | 'NONE' }
  reference_price: { value: number; unit: string; kind: string; source: string } | null
  revenue_standing: { status: string; label: string }
  statement: string
  cash_profile_computed: boolean
  segments: Segment[]
  transfer: { streams: { stream: string; quantity: number; unit: string; basis?: string; transfer_price_eur_per_unit?: number | null }[]
    direction: 'OUT_TO_SUBPROJECT' | 'IN_FROM_PARENT'; version_number?: number } | null
  open_items: { kind: string; text: string }[]
  not_computed: Record<string, string>
  people: Record<string, { name?: string; organisation?: string }>
  /** B5, present only while the server flag PEER_POSITION_ENABLED is on. Internal readers only (Q9). */
  peer_position?: PeerPosition | null
  /** B5, present only while the cohort is below five. May go outside GEX with its label and sources (Q10). */
  open_market_yardstick?: OpenMarketYardstick
}
export interface PeerMetric {
  key: string; label: string; status: 'SHOWN' | 'NO_COMPARISON' | 'NOT_COMPUTED'; message: string; unit?: string
  n?: number; p25?: number; p50?: number; p75?: number; value?: number | null; position?: string | null
}
export interface PeerPosition {
  status: 'SHOWN' | 'NO_COMPARISON'; message?: string; n?: number; internal_only: true; computed_at?: string; snapshot_hash?: string
  cohort?: { matched_dimensions: string[]; production_pathway: string; scale_band: string; currency: string; min_cohort: number
    size_after_each_dimension: Record<string, number> | any }
  metrics?: PeerMetric[]; metrics_unavailable?: Record<string, string>
}
export interface YardstickFigure {
  metric: string; recorded: boolean; reason?: string; value_base?: number; unit?: string; currency?: string
  price_base_date?: string; source_name?: string; source_url?: string; approved_by?: string
}
export interface OpenMarketYardstick { label: string; marker: string; no_comparison: string; figures: Record<string, YardstickFigure> }

async function get<T>(path: string): Promise<T> {
  const res = await fetch(path, { headers: getAuthHeader() })
  const body = await res.json().catch(() => ({}))
  if (!res.ok) {
    const d = body?.detail
    throw Object.assign(new Error(typeof d === 'string' ? d : d?.message ?? `The server answered ${res.status}.`), { status: res.status })
  }
  return body as T
}

export function teaResultsPath(projectId: string, claimId?: string | null, versionId?: string | null) {
  const q = new URLSearchParams()
  if (claimId) q.set('claim_id', claimId)
  if (versionId) q.set('version_id', versionId)
  const s = q.toString()
  return `/api/v1/calculation-chain/${encodeURIComponent(projectId)}/tea-results${s ? `?${s}` : ''}`
}

export function useTeaResults(projectId: string | null, claimId?: string | null, versionId?: string | null) {
  return useQuery({
    queryKey: ['tea-results', projectId, claimId ?? null, versionId ?? null], enabled: !!projectId, retry: false,
    queryFn: () => get<TeaResults>(teaResultsPath(projectId!, claimId, versionId)),
  })
}

export function useConsolidated(parentId: string | null, enabled: boolean) {
  return useQuery({
    queryKey: ['consolidated', parentId], enabled: !!parentId && enabled, retry: false,
    queryFn: () => get<any>(`/api/v1/calculation-chain/${encodeURIComponent(parentId!)}/consolidated`),
  })
}

// ── reading the object (no arithmetic beyond unit scaling and sums of stored parts for a chart's bars) ──

export const analysis = (r: TeaResults) => (r.run?.tea_inputs?.analysis ?? {}) as any
export const breakdown = (r: TeaResults) => (analysis(r).breakdown ?? {}) as any
export const results = (r: TeaResults) => (r.version?.results ?? {}) as any
export const personOf = (r: TeaResults, id?: string | null) => {
  const p = id ? r.people?.[id] : undefined
  return p?.name ? `${p.name}${p.organisation ? `, ${p.organisation}` : ''}` : id ?? 'not recorded'
}
export const sum = (o: Record<string, number> | undefined) => Object.values(o ?? {}).reduce((a, b) => a + (Number(b) || 0), 0)

/** The covenant minimum DSCR the project's record states, or null. No version or run in the payload carries one today, so no
 *  band is drawn; when the record gains the field, this is the one place that reads it (brief B5: never a constant). */
export const covenantOf = (r: TeaResults): number | null => {
  const v = (r.version?.results as any)?.debt_metrics?.dscr_covenant_min
  return typeof v === 'number' && Number.isFinite(v) ? v : null
}
