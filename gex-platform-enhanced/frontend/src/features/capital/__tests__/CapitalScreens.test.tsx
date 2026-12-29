import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { CapitalLadder } from '../CapitalLadder'
import { CapitalPoliciesPage } from '../CapitalPoliciesPage'

vi.mock('@/contexts/ProjectContext', () => ({
  useSelectedProject: () => ({ selectedProjectId: 'p1', setSelectedProjectId: () => {} }),
}))
vi.mock('@/hooks/useVisibleProjects', () => ({ useVisibleProjects: () => ({ projects: [{ id: 'p1', name: 'Plant one' }] }) }))

const event = { event_id: 'e1', institution_id: 'bank_a', instrument: 'PROJECT_EQUITY', step: 5,
  state: 'awaiting_confirmation', in_effect: false, decided_at: '2026-01-10', recorded_by: 'u_one' }
const ladder = (institution_id: string, extra = {}) => ({
  institution_id, instrument: 'PROJECT_EQUITY', step_1_potential_eligibility: true,
  step_2_engagement_ready: 'NOT_ASSESSABLE', step_3_due_diligence_ready: 'NO_APPROVED_POLICY',
  step_4_conditional_approval: null, step_5_binding_commitment: null, step_6_available_for_drawdown: null,
  rules: {}, blocking_conditions: ['GEX computes no P90 DSCR'], ...extra,
})
const eligibility = (you: object, ladders: object[]) => ({
  project_id: 'p1', evaluated_at: null, readiness: { status: 'CURRENT', message: null },
  instruments: { PROJECT_EQUITY: 'Project equity' }, ladders, you,
})

function serve(answer: (url: string) => unknown, status = 200) {
  const calls: { url: string; body?: any }[] = []
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ url, body: init?.body ? JSON.parse(init.body as string) : undefined })
    return { ok: status < 300, status, json: async () => answer(url) }
  }))
  return calls
}
const show = (el: React.ReactElement) => render(<MemoryRouter>{el}</MemoryRouter>)
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

describe('the capital ladder', () => {
  const owner = { role: 'owner', user_id: 'o', company_id: 'own', can_record: false }

  it('never shows a step GEX cannot judge as met', async () => {
    serve(() => eligibility(owner, [ladder('GEX')]))
    show(<CapitalLadder projectId="p1" />)
    await screen.findByText('Project equity')
    expect(screen.getAllByText('Met')).toHaveLength(1)
    expect(screen.getByText('Not assessable')).toBeTruthy()
    expect(screen.getByText('No approved policy')).toBeTruthy()
    expect(screen.getByText('Default assumptions by GEX')).toBeTruthy()
    expect(document.body.textContent).not.toMatch(/unlock/i)
  })

  it('offers the owner no way to record a decision', async () => {
    serve(() => eligibility(owner, [ladder('bank_a', { step_5_binding_commitment: event })]))
    show(<CapitalLadder projectId="p1" />)
    fireEvent.click(await screen.findByText('Project equity'))
    expect(screen.getByText('Awaiting second person')).toBeTruthy()
    expect(screen.queryByText('Record decision')).toBeNull()
    expect(screen.queryByText('Confirm')).toBeNull()
  })

  it('lets a second person of the bank confirm, not the recorder', async () => {
    const data = (user_id: string) => eligibility(
      { role: 'provider', user_id, company_id: 'bank_a', can_record: true },
      [ladder('bank_a', { step_5_binding_commitment: event })])
    serve(() => data('u_one'))
    show(<CapitalLadder projectId="p1" />)
    fireEvent.click(await screen.findByText('Project equity'))
    expect(screen.queryByText('Confirm')).toBeNull()
    cleanup()
    const calls = serve(() => data('u_two'))
    show(<CapitalLadder projectId="p1" />)
    fireEvent.click(await screen.findByText('Project equity'))
    fireEvent.click(screen.getByText('Confirm'))
    await waitFor(() => expect(calls.some(c => c.url.endsWith('/capital-decisions/p1/e1/confirm'))).toBe(true))
  })

  it('says why when the server refuses', async () => {
    serve(() => ({ detail: { message: 'Verify your rights and permissions status.' } }), 403)
    show(<CapitalLadder projectId="p1" />)
    expect((await screen.findByRole('alert')).textContent).toContain('Verify your rights')
  })
})

describe('the bank rules page', () => {
  const policies = (role: string, rules: object[] = []) => ({
    rules, instruments: { PROJECT_EQUITY: 'Project equity' }, conditions: { dscr_min: 'Minimum cover' },
    labels: { BANK: 'Bank policy' }, you: { role, user_id: 'u_one', company_id: 'bank_a', can_write: true },
  })
  const rule = { rule_id: 'r1', level: 'BANK', institution_id: 'bank_a', project_id: null, instrument: 'PROJECT_EQUITY',
    condition: 'dscr_min', value: '1.3', source_name: 'policy', state: 'proposed', proposed_by: 'u_one', approved_by: null }

  it('gives the proposer no Approve button', async () => {
    serve(() => policies('bank', [rule]))
    show(<CapitalPoliciesPage />)
    await screen.findByText('a second person approves')
    expect(screen.queryByText('Approve')).toBeNull()
  })

  it('sends an owner entry to the entered route, with the project', async () => {
    const calls = serve(() => policies('owner'))
    show(<CapitalPoliciesPage />)
    fireEvent.change(await screen.findByLabelText('Bank name'), { target: { value: 'Other Bank' } })
    fireEvent.change(screen.getByLabelText('Funding type'), { target: { value: 'PROJECT_EQUITY' } })
    fireEvent.change(screen.getByLabelText('Condition'), { target: { value: 'dscr_min' } })
    fireEvent.change(screen.getByLabelText('Value'), { target: { value: '1.2' } })
    fireEvent.change(screen.getByLabelText('Source document'), { target: { value: 'letter' } })
    fireEvent.click(screen.getByText('Record'))
    await waitFor(() => expect(calls.find(c => c.url.endsWith('/capital-policies/entered'))?.body)
      .toMatchObject({ institution_id: 'Other Bank', project_id: 'p1', value: '1.2' }))
  })

  it('picks the value from a drop-down, several gates at once, and a figure can be typed', async () => {
    const calls = serve(() => ({
      ...policies('owner'),
      conditions: { dscr_min: 'Minimum cover', required_gates: 'Gates required' },
      choices: {
        dscr_min: [{ value: '1.3', label: '1.30' }],
        required_gates: [{ value: 'G0_A', label: 'G0 First' }, { value: 'G1_B', label: 'G1 Second' }],
      },
    }))
    show(<CapitalPoliciesPage />)
    fireEvent.change(await screen.findByLabelText('Bank name'), { target: { value: 'Other Bank' } })
    fireEvent.change(screen.getByLabelText('Funding type'), { target: { value: 'PROJECT_EQUITY' } })
    fireEvent.change(screen.getByLabelText('Condition'), { target: { value: 'dscr_min' } })
    fireEvent.change(screen.getByLabelText('Value'), { target: { value: 'other' } })
    fireEvent.change(screen.getByLabelText('Other value'), { target: { value: '1.33' } })
    // Changing the condition drops the value chosen for the other one.
    fireEvent.change(screen.getByLabelText('Condition'), { target: { value: 'required_gates' } })
    expect(screen.queryByLabelText('Other value')).toBeNull()
    fireEvent.change(screen.getByLabelText('Source document'), { target: { value: 'letter' } })
    expect((screen.getByText('Record') as HTMLButtonElement).disabled).toBe(true)
    fireEvent.click(screen.getByLabelText('G1 Second'))
    fireEvent.click(screen.getByLabelText('G0 First'))
    fireEvent.click(screen.getByText('Record'))
    await waitFor(() => expect(calls.find(c => c.url.endsWith('/capital-policies/entered'))?.body)
      .toMatchObject({ condition: 'required_gates', value: 'G0_A,G1_B' }))
  })
})
