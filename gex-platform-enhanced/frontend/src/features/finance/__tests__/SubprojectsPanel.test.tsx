/**
 * Management subprojects on the Calculation chain (India demo E1, 27 Nov 2026): the transfer is listed with
 * its basis; the consolidated view shows the elimination line; a transfer with no price says so instead of 0.
 */
import { render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { SubprojectsPanel } from '../SubprojectsPanel'

const LISTING = { parent: null, can_link: false, can_record_transfer: false, meaning: 'A management subproject.',
  subprojects: [{ subproject_id: 'meoh', project_name: 'Kutch e-Methanol Demo', transfer: { version_number: 1,
    recorded_at: '2026-11-27T10:00:00+00:00', streams: [{ stream: 'hydrogen', quantity: 134.01, unit: 't/yr',
      basis: '50% of usable H2 by mass', transfer_price_eur_per_unit: null }] } }] }
const CONSOLIDATED = {
  segments: [{ project_id: 'h2', project_name: 'Kutch Solar Hydrogen Demo', version_number: 1, case_name: 'Base case',
    npv_unlevered_eur: -20e6, unlevered_irr: null },
    { project_id: 'meoh', project_name: 'Kutch e-Methanol Demo', version_number: 1, case_name: 'Base case',
      npv_unlevered_eur: -5e6, unlevered_irr: null }],
  years: [{ year: 1, h2: { revenue: 1e6 }, meoh: { revenue: 0.8e6 }, elimination_eur: null,
    consolidated: { revenue: 1.8e6, ebitda: 0.2e6 } }],
  checks: [{ check: 'meoh: hydrogen not bought', result: 'PASS', detail: 'boundary answer INTERNAL_TRANSFER' }],
  consolidated_returns: { npv: -25e6, irr: null, rate: 0.09 }, rate_basis: "the parent case's own project hurdle",
  basis: 'Each segment is its latest published case.', internal_amount_eur_per_year: null }

function mount(readsFinancialPlans: boolean) {
  vi.stubGlobal('fetch', vi.fn(async (url: string) =>
    new Response(JSON.stringify(String(url).endsWith('/consolidated') ? CONSOLIDATED : LISTING), { status: 200 })))
  render(<QueryClientProvider client={new QueryClient()}>
    <SubprojectsPanel projectId="h2" readsFinancialPlans={readsFinancialPlans} /></QueryClientProvider>)
}

afterEach(() => vi.unstubAllGlobals())

describe('SubprojectsPanel', () => {
  it('lists the transfer with its basis, and an unpriced transfer is not shown as zero', async () => {
    mount(true)
    expect(await screen.findByText('Kutch e-Methanol Demo')).toBeInTheDocument()
    expect(screen.getByText('50% of usable H2 by mass')).toBeInTheDocument()
    expect(screen.getByText('no transfer price')).toBeInTheDocument()
    expect(await screen.findByTestId('consolidated')).toHaveTextContent('no transfer price stated')
    expect(screen.getByText(/hydrogen not bought/)).toBeInTheDocument()
  })

  it('no consolidated view for an owner function that reads no financial plans', async () => {
    mount(false)
    expect(await screen.findByText('Kutch e-Methanol Demo')).toBeInTheDocument()
    expect(screen.queryByTestId('consolidated')).toBeNull()
  })
})

describe('SubprojectsPanel, from the subproject', () => {
  it('names the parent project, never only its id', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ ...LISTING, subprojects: [],
      parent: { parent_project_id: 'proj_h2_x', parent_project_name: 'Kutch Solar Hydrogen Demo' } }), { status: 200 })))
    render(<QueryClientProvider client={new QueryClient()}><SubprojectsPanel projectId="meoh" readsFinancialPlans={false} /></QueryClientProvider>)
    expect(await screen.findByText('Kutch Solar Hydrogen Demo')).toBeInTheDocument()
    expect(screen.queryByText('proj_h2_x')).toBeNull()
  })
})
