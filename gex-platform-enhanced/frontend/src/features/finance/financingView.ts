// Helper (no screen): the ONE financing read for the Capital Stack and the Debt Waterfall (JML, 24 Nov 2026).
/**
 * GET /api/v1/returns-cases/{project}/financing-view. Figures are stored ones only:
 *   · published: the latest returns version built from the calculation chain, as this reader may see it;
 *   · working_cases (owner only): each financing case's latest version, with its ONE standing.
 * No screen computes, assumes, or falls back to the project record's CAPEX. Nothing published: it says so.
 */
import { useQuery } from '@tanstack/react-query'
import { getAuthHeader } from '@/lib/authToken'
import type { DebtMetrics } from './returnsModel'

/* eslint-disable @typescript-eslint/no-explicit-any */
export interface Standing { standing: 'ELIGIBLE' | 'NOT_ELIGIBLE' | 'DRAFT' | 'SUPERSEDED'; reasons: string[] }
export interface WorkingCase {
  currency?: string                       // D1: the case's amounts are in its TEA run's currency
  version_id: string; case_id: string; version_number: number; status: string; saved_at: string; saved_by: string
  tea_claim_id: string | null; fci_eur: number | null; debt_eur: number | null; grant_eur: number | null
  interest_rate: number | null; debt_tenor_years: number | null; uses_total_eur: number | null
  terms: Record<string, { value: any; source?: string; verification_status?: string }> | null
  standing: Standing
  tea_run: { claim_id: string; state: string; review_basis: string | null; capex_eur: number | null } | null
  funding: any | null
}
export interface ConstructionRow { period: number; capex: number; debt_draw: number; equity: number; grant: number; idc: number }
export interface Published {
  currency?: string                       // D1: the version's currency
  identity: { version_id: string; case_name: string; version_number: number; published_at: string; published_by: string;
    chain_traced: boolean; valuation_boundary_label?: string }
  review: { needs_review: boolean; changes: { what: string; detail: string }[] }
  figures: { fci_eur?: number; idc_eur?: number; debt_eur?: number; grant_eur?: number; equity_at_fid_eur?: number
    total_investment_eur?: number; construction?: ConstructionRow[]; debt_metrics?: DebtMetrics; levered_irr?: number | null
    unlevered_irr?: number | null; timeline?: { period: number; phase: string; project_flow: number; equity_flow: number }[] }
  terms: { interest_rate?: number; debt_tenor_years?: number; operating_years?: number }
  source_versions: any
  /** The TEA run the version cites (source_versions.tea_base_case.claim_id), and the rates its NPVs are
   *  discounted at, as stated on the case. The hurdle test is never sent (no verdict on any screen). */
  tea_claim_id?: string | null
  discount_rates?: { project_wacc_after_tax?: number | null; cost_of_equity?: number | null; cost_of_equity_basis?: string | null } | null
  remaining_assumptions: { name: string; value: any; source: string; verification_status: string }[]
  withheld: string[]
}
export interface FinancingView {
  project_id: string; disclosure: 'OWNER' | 'RETURNS_SHARE' | 'APPOINTED_ENGINEER'
  published: Published | null; published_none: string | null; working_cases?: WorkingCase[]
  people: Record<string, { name: string; organisation?: string }>
}

export async function fetchFinancingView(projectId: string): Promise<FinancingView> {
  const res = await fetch(`/api/v1/returns-cases/${encodeURIComponent(projectId)}/financing-view`, { headers: getAuthHeader() })
  if (res.status === 403) throw new Error('Verify your rights and permissions status.')
  if (!res.ok) throw new Error(`The financing view answered ${res.status}.`)
  return res.json()
}

export function useFinancingView(projectId: string | null | undefined) {
  const valid = !!projectId && projectId !== 'all'
  return useQuery({ queryKey: ['financing-view', projectId], queryFn: () => fetchFinancingView(projectId!), enabled: valid,
    staleTime: 0 })
}

export const eurM = (n: number | null | undefined) =>
  n == null || !Number.isFinite(n) ? '—' : `${(n / 1e6).toLocaleString('en-GB', { minimumFractionDigits: 1, maximumFractionDigits: 1 })}`
export const pct = (n: number | null | undefined, d = 2) =>
  n == null || !Number.isFinite(n) ? '—' : `${(n * 100).toFixed(d)}%`

export const STANDING_LABEL: Record<Standing['standing'], string> = {
  ELIGIBLE: 'Eligible — may feed a returns version', NOT_ELIGIBLE: 'Not eligible now', DRAFT: 'Draft', SUPERSEDED: 'Superseded',
}
