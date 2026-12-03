// The GreenMesh attribute chain object (backend core/attribute_chain.py, GET /calculation-chain/{p}/attribute-chain).
// Read-only: the screen renders this object and nothing else; no figure is computed in the browser.
import { useQuery } from '@tanstack/react-query'
import { getAuthHeader } from '@/lib/authToken'

export type AttributeState = 'RECORDED' | 'NOT_RECORDED' | 'NOT_IDENTIFIED'
export interface Planned { value: number | null; unit?: string | null; source?: string; basis?: string; required?: number | null; price?: number | null }
export interface ChainLink {
  kind: 'INPUT' | 'PRODUCT'
  stream: string
  label: string | null
  origin?: { code: string; label: string }
  planned: Planned | null
  attribute: { state: AttributeState; detail: string }
  custody?: { periods: number; closed_periods: number; lots: number; lot_kg: number; allocated_kg: number }
  tokens?: Record<string, number>
  confirmed_trades?: string[]
}
export interface ChainSegment {
  project_id: string; project_name?: string; role: 'PARENT' | 'SUBPROJECT' | 'PROJECT'
  withheld?: boolean; detail?: string; phase?: string | null; power_model?: string | null
  tea_run?: string | null; cost_basis_version?: number | null; links?: ChainLink[]
}
export interface AttributeChain {
  project: { project_id: string; project_name?: string }
  currency: string
  statement: string
  stage: 'BEFORE_PRODUCTION' | 'RECORDING'
  segments: ChainSegment[]
  mass_balance: { periods: number; closed_periods: number; lots: number; lot_kg: number; allocated_kg: number; label: string }
  evidence: { project_id: string; key: string; label: string; status: string; verified: boolean; note?: string | null }[]
  premium: { status: string; applied: { value: number; currency: string }; label: string
    reference: { proposed: number; in_force: number; currencies: string[]; label: string } }
  rules: { rule: string; valid_from: string | null; valid_to: string | null; legal_basis?: string | null }[]
  rules_note: string
  not_built: { item: string; detail: string }[]
}

export const attributeChainPath = (projectId: string) =>
  `/api/v1/calculation-chain/${encodeURIComponent(projectId)}/attribute-chain`

export function useAttributeChain(projectId: string | null) {
  return useQuery({
    queryKey: ['attribute-chain', projectId], enabled: !!projectId, retry: false,
    queryFn: async (): Promise<AttributeChain> => {
      const res = await fetch(attributeChainPath(projectId!), { headers: getAuthHeader() })
      const body = await res.json().catch(() => ({}))
      if (!res.ok) {
        const d = body?.detail
        throw Object.assign(new Error(typeof d === 'string' ? d : d?.message ?? `The server answered ${res.status}.`),
          { status: res.status })
      }
      return body as AttributeChain
    },
  })
}

/** A stream's display name: the catalogue's label when the server found one, else the record's key, readable. */
export function streamName(l: Pick<ChainLink, 'label' | 'stream'>): string {
  if (l.label) return l.label
  const s = String(l.stream ?? '')
  return s.length <= 4 ? s.toUpperCase() : s.charAt(0).toUpperCase() + s.slice(1).replace(/_/g, ' ')
}

export const STATE_WORDS: Record<AttributeState, string> = {
  RECORDED: 'Recorded', NOT_RECORDED: 'Not recorded', NOT_IDENTIFIED: 'Not identified',
}
