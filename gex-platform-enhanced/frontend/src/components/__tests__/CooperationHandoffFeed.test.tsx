/**
 * CooperationHandoffFeed shows recorded activity only (2026-11-25).
 *
 * Before, a hand-written FALLBACK_EVENTS list ("Dr. Claire Hoffmann, Risk
 * Engineer · Munich Re", "Jean-Pierre Moreau · Engie Trading", timestamps such
 * as '2026-03-25T14:22:00Z') was shown with no project selected and whenever
 * the activity read failed, as if it had been recorded.
 *
 * 1. Source guard: the component names none of those people or firms and types
 *    no ISO date. Matched on the text, comments included.
 * 2. Rendered: no project -> a prompt; failed read -> "Activity could not be
 *    read", never empty; empty response -> "No recorded event"; recorded events
 *    with their recorded actor and time; 'project_truth' events labelled
 *    "Derived, not recorded"; an undated record reads "No time recorded".
 */
import { render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import source from '../CooperationHandoffFeed.tsx?raw'

// The people and firms the old fallback invented, and those a future edit might
// type the same way. Extend, never shorten.
const PERSONAS = /\b(Hoffmann|Claire|Moreau|Jean-Pierre|Ferreira|Isabel|Al-Rashidi|Ahmed|Munich Re|Engie|EIB|EKF|NovADes|Ryanair|Rabobank|ING|NordLB|Allianz|Siemens|ABN AMRO)\b/
// A hand-typed date or timestamp.
const ISO_DATE = /\b20\d{2}-\d{2}-\d{2}/
const FALLBACK = /FALLBACK|demo data/i

const state = vi.hoisted(() => ({ mode: 'events' as 'events' | 'empty' | 'error' }))

const RECORDED = [
  { id: 'commitment:c1', type: 'COMMITMENT_SIGNED', status: 'COMPLETED', timestamp: '2026-11-20T09:15:00+00:00',
    title: 'Commitment recorded', actor: 'usr_recorded_signer', actor_role: 'Initiator',
    project_id: 'proj_t', project_name: 'Test Plant', details: 'From commitment_records.',
    knowledge_loss_risk: 'LOW', source: 'commitment_signature' },
  { id: 'truth:proj_t:pricing-reference', type: 'OFFTAKER_DECISION', status: 'BLOCKED', timestamp: '2026-11-25T12:00:00+00:00',
    title: 'Reference price not yet defensible', actor: 'GEX Task Router', actor_role: 'Decision orchestrator',
    project_id: 'proj_t', project_name: 'Test Plant', details: 'Computed.', knowledge_loss_risk: 'HIGH',
    source: 'project_truth' },
  { id: 'snapshot:proj_t', type: 'WORKFLOW_ADVANCE', status: 'PENDING', timestamp: null,
    title: 'Bankability snapshot refreshed', actor: 'GEX PF Engine', actor_role: 'Automated decision engine',
    project_id: 'proj_t', project_name: 'Test Plant', details: 'Row has no evaluated_at.', knowledge_loss_risk: 'LOW',
    source: 'bankability_snapshot' },
]

vi.mock('@/api', () => ({
  projectActivityAPI: {
    listForProject: vi.fn(async () => {
      if (state.mode === 'error') throw new Error('503')
      return { project_id: 'proj_t', events: state.mode === 'empty' ? [] : RECORDED }
    }),
  },
}))

async function renderFeed(projectId?: string) {
  const { CooperationHandoffFeed } = await import('../CooperationHandoffFeed')
  return render(<CooperationHandoffFeed projectId={projectId} maxItems={5} />)
}

describe('CooperationHandoffFeed source guard', () => {
  it('each pattern catches what it names (negative check)', () => {
    expect(PERSONAS.test("actor: 'Dr. Claire Hoffmann'")).toBe(true)
    expect(PERSONAS.test("actorRole: 'Risk Engineer · Munich Re'")).toBe(true)
    expect(ISO_DATE.test("timestamp: '2026-03-25T14:22:00Z'")).toBe(true)
    expect(FALLBACK.test('const FALLBACK_EVENTS')).toBe(true)
    expect(PERSONAS.test('recorded activity, pricing engine')).toBe(false)
  })

  it('names no invented person or firm', () => {
    expect(source.match(PERSONAS)).toBeNull()
  })

  it('types no date and keeps no fallback list', () => {
    expect(source.match(ISO_DATE)).toBeNull()
    expect(source.match(FALLBACK)).toBeNull()
  })
})

describe('CooperationHandoffFeed renders recorded activity only', () => {
  it('with no project, asks for one and shows no event', async () => {
    state.mode = 'events'
    const { container } = await renderFeed(undefined)
    expect(screen.getByText(/Select a project/)).toBeTruthy()
    expect(container.textContent).not.toMatch(/Commitment recorded|Reference price/)
  })

  it('shows recorded events and labels derived ones', async () => {
    state.mode = 'events'
    const { container } = await renderFeed('proj_t')
    await waitFor(() => expect(screen.getByText('Commitment recorded')).toBeTruthy())
    const text = container.textContent ?? ''
    expect(text).toContain('usr_recorded_signer')
    expect(screen.getAllByText('Derived, not recorded')).toHaveLength(1)
    expect(text).toMatch(/Computed at read, /)
    // A recorded event whose row carries no time says so; it is never given one.
    expect(screen.getAllByText('No time recorded')).toHaveLength(1)
    expect(text).not.toMatch(/Invalid Date|01 Jan 1970/)
    expect(text.match(PERSONAS)).toBeNull()
  })

  it('an empty response says "No recorded event"', async () => {
    state.mode = 'empty'
    await renderFeed('proj_t')
    await waitFor(() => expect(screen.getByText('No recorded event')).toBeTruthy())
  })

  it('a failed read says so and is not shown as empty or invented', async () => {
    state.mode = 'error'
    const { container } = await renderFeed('proj_t')
    await waitFor(() => expect(screen.getByText(/Activity could not be read/)).toBeTruthy())
    expect(screen.queryByText('No recorded event')).toBeNull()
    expect((container.textContent ?? '').match(PERSONAS)).toBeNull()
  })
})
