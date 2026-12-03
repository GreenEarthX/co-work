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
}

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
