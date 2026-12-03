/**
 * GreenFuelThread shows recorded events only (2026-11-25).
 *
 * Before, the trail was built from gate percentages with invented actors
 * ("NordLB (Henrik Vost)", "Allianz (Florian Schmidt)", "Siemens Energy (Olaf
 * Jacques)") and hand-typed quarters ("Q1 2026"). No record said any of it.
 *
 * 1. Source guard: the component's source names no persona or counterparty and
 *    types no quarter or "Ongoing" date. Matched on the text, comments included.
 * 2. Rendered: every actor and time on screen comes from the evidence ledger
 *    response; an empty ledger says "No recorded event"; a failed read says so
 *    and is never shown as empty.
 */
import { render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { describe, expect, it, vi } from 'vitest'

import source from '../GreenFuelThread.tsx?raw'

// The personas and counterparties the old trail invented, and any company or
// person a future edit might type in the same way. Extend, never shorten.
const PERSONAS = /\b(Olaf|Henrik|Florian|Frank|Jacques|Vost|Schmidt|NordLB|NORD\/LB|Allianz|Z[üu]rich|Siemens|Munich Re|ABN AMRO)\b/
// A quarter or a vague date written as a display value.
const QUARTER = /\bQ[1-4]\s*(?:20)?\d{2}\b|['"`]Ongoing['"`]/
// A quarter fabricated from a date string (the old `.replace('-', ' Q')`).
const QUARTER_BUILDER = /['"`]\s*Q['"`]/

const state = vi.hoisted(() => ({ mode: 'events' as 'events' | 'empty' | 'error' }))

const RECORDED = [
  { evidence_key: 'site_lease_signed', old_status: 'SUBMITTED', new_status: 'VERIFIED',
    actor: 'usr_recorded_reviewer', at: '2026-11-20T09:15:00+00:00', document_sha256: 'ab'.repeat(32) },
  { evidence_key: 'grid_offer', old_status: null, new_status: 'NOT_STARTED',
    actor: 'ops:raise_requests', at: '2026-10-30 10:37:22', document_sha256: null },
]

vi.mock('@/api', () => ({
  bankabilityAPI: {
    listEvidenceEvents: vi.fn(async (pid: string) => {
      if (state.mode === 'error') throw new Error('403')
      return { project_id: pid, events: state.mode === 'empty' ? [] : RECORDED }
    }),
  },
}))
vi.mock('@/contexts/UserRoleContext', () => ({
  useUserRole: () => ({ role: { company_type: 'THIRD_PARTY', service_type: 'BANK', business_function: 'FINANCE_TREASURY' } }),
}))

const gate = (id: string, pct: number, done = false) => ({ id, name: id, completion_pct: pct, is_complete: done })
const PROJECT: any = {
  id: 'proj_t', name: 'Test Plant', molecule: 'NH3', location: 'Somewhere', capacity_mtpd: 10,
  status: 'development', owner_company: 'Owner Co', associated_companies: ['Allianz SE'],
  completion_date: '2027-03-01',
  molecule_gating: { molecule_insurance_placed: true },
  bankability: {
    overall_completion: 90,
    unlocked_capital: [],
    capital_status: [{ name: 'Senior debt', amount: '100', commitment_status: 'CREDIT_APPROVED' }],
    gates: [gate('G0_SITE_RIGHTS', 100, true), gate('G1_GRID_UTILITIES', 50), gate('G4_OFFTAKE_BANKABLE', 40),
      gate('G5_EPC_RISK_PRICED', 30), gate('G8_AUDIT_GRADE_MODEL', 60)],
  },
}

async function renderThread() {
  const { GreenFuelThread } = await import('../GreenFuelThread')
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}><MemoryRouter><GreenFuelThread projects={[PROJECT]} /></MemoryRouter></QueryClientProvider>,
  )
}

describe('GreenFuelThread source guard', () => {
  it('each pattern catches what it names (negative check)', () => {
    expect(PERSONAS.test("actor: 'NordLB (Henrik Vost)'")).toBe(true)
    expect(PERSONAS.test("actor: 'Allianz (Florian Schmidt)'")).toBe(true)
    expect(PERSONAS.test("c.includes('Zürich')")).toBe(true)
    expect(QUARTER.test("timestamp: 'Q1 2026'")).toBe(true)
    expect(QUARTER.test("timestamp: 'Q3 25'")).toBe(true)
    expect(QUARTER.test("timestamp: 'Ongoing'")).toBe(true)
    expect(QUARTER_BUILDER.test(".replace('-', ' Q')")).toBe(true)
    expect(PERSONAS.test('evidence ledger')).toBe(false)
    expect(QUARTER.test('QUARTER_BUILDER')).toBe(false)
  })

  it('names no persona or counterparty', () => {
    expect(source.match(PERSONAS)).toBeNull()
  })

  it('types no quarter and builds none', () => {
    expect(source.match(QUARTER)).toBeNull()
    expect(source.match(QUARTER_BUILDER)).toBeNull()
  })
})

describe('GreenFuelThread renders recorded events only', () => {
  it('shows each recorded event with its recorded actor and time', async () => {
    state.mode = 'events'
    const { container } = await renderThread()
    await waitFor(() => expect(screen.getByText('site_lease_signed: SUBMITTED → VERIFIED')).toBeTruthy())
    expect(screen.getByText('grid_offer: none → NOT_STARTED')).toBeTruthy()
    const text = container.textContent ?? ''
    expect(text).toContain('usr_recorded_reviewer')
    expect(text).toContain('ops:raise_requests')
    // A time without an offset is shown verbatim, never given a zone.
    expect(text).toContain('2026-10-30 10:37:22 (no time zone recorded)')
    expect(text).toContain('2 recorded evidence events')
    // The fixture carries an insurer name, an insurance flag and committed
    // capital: none of it may turn into an actor or an event on screen.
    expect(text.match(PERSONAS)).toBeNull()
    expect(text.match(QUARTER)).toBeNull()
    expect(text).not.toMatch(/insurance placed|capital lines? committed|carbon credits|bankable asset/i)
  })

  it('an empty ledger says "No recorded event"', async () => {
    state.mode = 'empty'
    const { container } = await renderThread()
    await waitFor(() => expect(screen.getByText('No recorded event')).toBeTruthy())
    expect((container.textContent ?? '').match(PERSONAS)).toBeNull()
  })

  it('a failed read says so and is not shown as empty', async () => {
    state.mode = 'error'
    await renderThread()
    await waitFor(() => expect(screen.getAllByText(/Recorded events could not be read/).length).toBeGreaterThan(0))
    expect(screen.queryByText('No recorded event')).toBeNull()
  })
})
