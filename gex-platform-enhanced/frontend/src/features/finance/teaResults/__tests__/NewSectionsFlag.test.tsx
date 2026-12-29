/** WP4 additions sit behind VITE_TEA_RESULTS_NEW_SECTIONS: on by default (JML, 18 Dec 2026), off when set to 'false'. */
import { fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { TeaResultsView } from '../TeaResultsPage'
import { teaResultsNewSections } from '@/lib/featureFlags'

const CP = { periods: [0, 1], discounted: [-1e6, 1e6], cumulative: [-1e6, 0], cumulative_discounted: [-1e6, 0], peak_requirement: { value: 1e6, period: 0 },
  payback_undiscounted_years: 1, payback_discounted_years: null }
const r = () => ({ project: { project_id: 'p', project_name: 'P' }, access: 'OWNER', currency: 'USD',
  run: { claim_id: 'C', lcop: 5, run_by: 'u', engine_version: '3', created_at: '2026-12-01T10:00:00Z', report: { ref: 'R' }, inputs_now: { status: 'UNCHANGED' },
    tea_inputs: { request: {}, defaults_used: [], analysis: { cost_basis: { currency: 'USD', cost_year: 2026 }, escalation: { cost_base_year: 2026, lines: [], source: 's', series: [], construction: null, construction_reason: 'n' },
      breakdown: { per_kg: { capital: 3, fixed: {}, variable: {}, by_product_credit: 0, levelized_cost: 5 }, capital_costs: {}, years: [] },
      sensitivity: { tornado: [{ parameter: 'utilization', label: 'Utilisation', low_input: 0.8, base_input: 0.9, high_input: 1.1, low_lcop: 6, high_lcop: 5, range_basis: 'x' }] } } } },
  cost_basis: null, version: { identity: { case_name: 'c', version_number: 1 }, currency: 'USD', results: { npv_unlevered_eur: 1, unlevered_irr: 0.1,
    flows: { first_period: 0, unlevered: [-1e6, 1e6] }, timeline: [], cash_profile: CP } },
  version_note: null, basis: null, rate: { value: 0.1, basis: 'STATED' }, reference_price: null, revenue_standing: { status: 'x', label: 'x' }, statement: 's',
  cash_profile_computed: true, segments: [], transfer: null, open_items: [], not_computed: { consolidated_levelised_cost: 'n', one_way_curves: 'n' }, people: {} } as any)
const open = (tab: string) => { render(<MemoryRouter><TeaResultsView r={r()} /></MemoryRouter>); fireEvent.click(screen.getByRole('tab', { name: tab })) }
afterEach(() => vi.unstubAllEnvs())

describe('the WP4 sections flag', () => {
  it('is on unless set to false', () => {
    expect(teaResultsNewSections()).toBe(true)
    vi.stubEnv('VITE_TEA_RESULTS_NEW_SECTIONS', 'false'); expect(teaResultsNewSections()).toBe(false)
    vi.stubEnv('VITE_TEA_RESULTS_NEW_SECTIONS', 'true'); expect(teaResultsNewSections()).toBe(true)
  })
  it('on: month/week selector, fixed-capital recovery row, utilisation note and escalation are shown', () => {
    open('Cash flow and returns'); expect(screen.getByTestId('granularity')).toBeTruthy()
    expect(screen.getByText('Capital recovery, undiscounted, fixed capital only')).toBeTruthy()
    fireEvent.click(screen.getByRole('tab', { name: 'Sensitivity' })); expect(screen.getByTestId('over-nameplate')).toBeTruthy()
    fireEvent.click(screen.getByRole('tab', { name: 'Capital and funding' })); expect(screen.getByTestId('escalation')).toBeTruthy()
  })
  it('off: the screen is as before WP4 in those four places', () => {
    vi.stubEnv('VITE_TEA_RESULTS_NEW_SECTIONS', 'false')
    open('Cash flow and returns'); expect(screen.queryByTestId('granularity')).toBeNull()
    const t = within(screen.getByTestId('returns-table'))
    expect(t.getByText('Capital recovery, undiscounted')).toBeTruthy(); expect(t.queryByText(/fixed capital only/)).toBeNull()
    fireEvent.click(screen.getByRole('tab', { name: 'Sensitivity' })); expect(screen.queryByTestId('over-nameplate')).toBeNull()
    fireEvent.click(screen.getByRole('tab', { name: 'Capital and funding' })); expect(screen.queryByTestId('escalation')).toBeNull()
  })
})
