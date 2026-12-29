// Screen: Hook (no screen)
/** Calls to the capital eligibility routes. The bearer is added by the fetch bridge. */
export interface Rule { value: string; level: string; label: string; rule_id: string; source: string }
export interface DecisionEvent {
  event_id: string; institution_id: string; instrument: string; step: 4 | 5 | 6
  state: string; in_effect: boolean; decided_at: string; recorded_by: string
}
export type StepValue = boolean | 'NO_APPROVED_POLICY' | 'NOT_ASSESSABLE'
export interface Ladder {
  institution_id: string; instrument: string; gate_basis?: string
  step_1_potential_eligibility: StepValue; step_2_engagement_ready: StepValue
  step_3_due_diligence_ready: StepValue
  step_4_conditional_approval: DecisionEvent | null
  step_5_binding_commitment: DecisionEvent | null
  step_6_available_for_drawdown: DecisionEvent | null
  rules: Record<string, Rule>; blocking_conditions: string[]
}
export interface Eligibility {
  project_id: string; evaluated_at: string | null
  readiness: { status: string; message: string | null }
  instruments: Record<string, string>; ladders: Ladder[]
  you: { role: 'owner' | 'provider' | 'gex'; user_id: string; company_id: string | null; can_record: boolean }
}
export interface PolicyRule {
  rule_id: string; level: string; institution_id: string; project_id: string | null
  instrument: string; condition: string; value: string; source_name: string
  state: string; proposed_by: string; approved_by: string | null
}
export interface Policies {
  rules: PolicyRule[]; instruments: Record<string, string>; conditions: Record<string, string>
  choices?: Record<string, { value: string; label: string }[]>
  labels: Record<string, string>
  you: { role: 'gex' | 'bank' | 'owner'; user_id: string; company_id: string | null; can_write: boolean }
}

export async function capitalCall<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api/v1/${path}`, body === undefined ? undefined : {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    const d = data?.detail
    throw new Error((typeof d === 'string' && d) || d?.message || `The server answered ${res.status}.`)
  }
  return data as T
}

/** sha256 of a file, computed in the browser: the document itself is not uploaded. */
export async function fileSha256(file: File): Promise<string> {
  const hash = await crypto.subtle.digest('SHA-256', await file.arrayBuffer())
  return Array.from(new Uint8Array(hash), b => b.toString(16).padStart(2, '0')).join('')
}
