/**
 * The TEA results screen (India demo v4, Phase 2). It renders the results object and nothing else:
 * the figures on screen are the API's, the currency and the rate are the object's, an IRR without a root says
 * "Not defined", a figure no engine computed says so, and the committee report is a draft nobody approved.
 */
import { fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { TeaResultsView } from '../TeaResultsPage'
import type { TeaResults } from '../api'

const RUN = {
  claim_id: 'CLM-MBC-1', lcop: 15.1157, run_by: 'u_epc', engine: 'openpytea', engine_version: '3.2.3', created_at: '2026-11-29T10:00:00Z',
  report: { ref: 'GEX-TEA-1-abc' }, inputs_now: { status: 'UNCHANGED' },
  tea_inputs: {
    request: { fuel_id: 'H2', quote_plant: { variable_opex: { water: { consumption: 32.7, unit: 'm3/day', price: 2, source: 'pack' } } } },
    defaults_used: [], feedstock_balance: [],
    analysis: {
      cost_basis: { currency: 'USD', cost_year: 2026 },
      breakdown: {
        project_lifetime: 20, plant_utilization: 0.3366, production_kg_per_year_full: 796400, note: 'Pre-tax, unfinanced.',
        per_kg: { capital: 12.28, fixed: { maintenance: 1.47, labour: 0.67, insurance: 0.67 }, variable: { water: 0.0273 }, by_product_credit: 0, levelized_cost: 15.1157 },
        capital_costs: { isbl: 24e6, osbl: 0, design_and_engineering: 0, contingency: 0, fixed_capital: 24e6, working_capital: 3.6e6 },
        variable_opex: { streams: { water: 8040 } }, fixed_opex: { components: { maintenance: 395500, operating_labor: 180000 } },
        years: [{ year: 1, production_kg: 268030 }],
      },
      sensitivity: { base_lcop: 15.1157, tornado: [
        { parameter: 'utilization', label: 'Utilisation', low_input: 0.2366, base_input: 0.3366, high_input: 0.4366, low_lcop: 21.49, high_lcop: 11.66, range_basis: '±10 points' },
        { parameter: 'installed_cost', label: 'Installed cost', low_input: 19.2e6, base_input: 24e6, high_input: 28.8e6, low_lcop: 12.66, high_lcop: 17.57, range_basis: '±20 %' }] },
    },
  },
}
const VERSION = {
  identity: { case_name: 'Base case', version_number: 2, published_at: '2026-11-29T11:00:00Z', currency: 'USD' }, currency: 'USD',
  results: {
    npv_unlevered_eur: -27_094_703, unlevered_irr: null, fci_eur: 24e6, devex_eur: 0.5e6, total_investment_eur: 24.5e6, idc_eur: 0.4e6,
    evaluation_rate: { rate: 0.10, basis: 'STATED' }, timing: { operating_life_years: 20, cod_months_after_fid: 24 },
    flows: { first_period: 0, unlevered: [-7.2e6, -16.8e6, 0.4e6, 0.5e6] },
    timeline: [{ period: 0, phase: 'CONSTRUCTION' }, { period: 1, phase: 'CONSTRUCTION' }, { period: 2, phase: 'OPERATIONS' }, { period: 3, phase: 'OPERATIONS' }],
    cash_profile: { periods: [0, 1, 2, 3], discounted: [-7.2e6, -15.27e6, 0.33e6, 0.38e6], cumulative: [-7.2e6, -24e6, -23.6e6, -23.1e6],
      cumulative_discounted: [-7.2e6, -22.47e6, -22.14e6, -21.76e6], peak_requirement: { value: 24e6, period: 1 },
      payback_undiscounted_years: null, payback_discounted_years: null },
    schedule: [{ year: 1, revenue: 1.6e6, opex: 0.9e6, ebitda: 0.7e6, output: 268030, tax_unlevered: 0, fcf_unlevered: 0.4e6 }],
    construction: [{ period: 0, capex: 7.2e6, debt_draw: 5e6, equity: 2.2e6 }],
  },
}
function results(over: Partial<TeaResults> = {}): TeaResults {
  return {
    project: { project_id: 'p_h2', project_name: 'Kutch Solar Hydrogen Demo' }, access: 'OWNER', currency: 'USD', run: RUN,
    cost_basis: { version_number: 1, molecule: 'H2', currency: 'USD', lines: [{ line_ref: 'H2-03', description: 'PEM 5 MW', kind: 'AGGREGATE',
      installed_cost_eur: 6e6, price_year: 2026, source: 'pack', status_label: 'Screening allowance, not a quotation' }] },
    version: VERSION, version_note: null, basis: { currency: 'USD', rate: 0.10, rate_basis: 'nominal', source: 'pack' },
    rate: { value: 0.10, basis: 'STATED' },
    reference_price: { value: 5.947, unit: 'USD/kg', kind: 'contract price', source: 'cost basis v1: expected selling price (contract price)' },
    revenue_standing: { status: 'CONTRACTED_ILLUSTRATIVE', label: 'Contracted (illustrative take-or-pay)' },
    statement: 'The levelised cost is 15.12 USD/kg, 9.17 USD/kg above the contract price of 5.95.',
    cash_profile_computed: true, segments: [], transfer: null, open_items: [{ kind: 'TEA', text: 'Feedstock balance not checked.' }],
    not_computed: { shared_infrastructure_allocation: 'Not allocated.', contracted_revenue_split: 'Not split.',
      consolidated_levelised_cost: 'None.', one_way_curves: 'Two points only.' },
    people: { u_epc: { name: 'Demo EPC Engineer', organisation: 'TEST — Coastal EPC Demo' } },
    ...over,
  } as TeaResults
}
const view = (r: TeaResults, initial: 'operator' | 'committee' = 'operator') =>
  render(<MemoryRouter><TeaResultsView r={r} initialView={initial} /></MemoryRouter>)

describe('the decision strip shows the object, and nothing else', () => {
  it('shows the API figures, the owner\'s rate and the statement as sent', () => {
    view(results())
    expect(screen.getByTestId('statement').textContent).toBe(results().statement)
    expect(within(screen.getByTestId('metric-lcop')).getByText('15.12')).toBeTruthy()
    expect(within(screen.getByTestId('metric-npv')).getByText('Net present value at 10.0 %')).toBeTruthy()
    expect(within(screen.getByTestId('metric-npv')).getByText('(27.09)')).toBeTruthy()
    expect(within(screen.getByTestId('metric-npv')).getByText(/owner's stated rate/)).toBeTruthy()
    expect(within(screen.getByTestId('metric-recovery')).getByText('Not reached')).toBeTruthy()
  })

  it('says "Not defined" for an IRR without a root, never a number', () => {
    view(results())
    expect(within(screen.getByTestId('metric-irr')).getByText('Not defined')).toBeTruthy()
  })

  it('says what is not computed when no returns version cites the run', () => {
    view(results({ version: null, version_note: 'No returns version cites this run yet.' }))
    expect(screen.getAllByText(/Not computed by this run/).length).toBeGreaterThan(0)
    expect(screen.queryByTestId('metric-npv')).toBeNull()
  })

  it('carries no verdict', () => {
    view(results())
    expect(screen.queryByText(/meet(s)? (the )?hurdle/i)).toBeNull()
    expect(screen.queryByText(/below hurdle|above hurdle/i)).toBeNull()
  })
})

describe('every tab is in the run\'s currency', () => {
  it('never shows EUR or € on a USD run, on any tab', () => {
    const { container } = view(results())
    for (const tab of ['Summary', 'Capital and funding', 'Operating cost and revenue', 'Cash flow and returns', 'Sensitivity']) {
      fireEvent.click(screen.getByRole('tab', { name: tab }))
      expect(container.textContent).not.toMatch(/\bEUR\b|€/)
      expect(container.textContent).toMatch(/USD/)
    }
  })

  it('states each cost line\'s source and status', () => {
    view(results())
    fireEvent.click(screen.getByRole('tab', { name: 'Capital and funding' }))
    expect(screen.getByText('Screening allowance, not a quotation')).toBeTruthy()
    expect(screen.getByText(/Allocation: Not computed by this run/)).toBeTruthy()
  })
})

describe('the committee report', () => {
  it('is a draft with an unsigned approval and the run in its document control', () => {
    view(results(), 'committee')
    const dc = screen.getByTestId('document-control')
    expect(dc.textContent).toMatch(/Draft for committee review — not approved/)
    expect(dc.textContent).toMatch(/GEX-TEA-1-abc/)
    expect(screen.getByTestId('sign-off').textContent).toMatch(/Approved bynot approved/)
    expect(screen.getByTestId('appendix-cash-flow')).toBeTruthy()
    expect(screen.getByTestId('committee-report').textContent).not.toMatch(/\bEUR\b|€/)
  })
})
