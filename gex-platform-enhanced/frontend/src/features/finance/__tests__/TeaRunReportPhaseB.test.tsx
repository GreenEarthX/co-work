/**
 * TEA run report, Phase B (JML, 26 Nov 2026; docs/TEA_RESULTS_SCREEN_BRIEF.md):
 * escalation per line and over construction (disclosure), the Gabillon floor and circularity,
 * returns READ from the financing view (no hurdle, no verdict), "By-product revenue", the
 * committee print, and source guards (no fuel names, no browser arithmetic on stored figures).
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, within } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { TeaRunReport } from '../TeaRunReport'
import { CostEscalation } from '../TeaReportSections'

/* eslint-disable @typescript-eslint/no-explicit-any */
const years = [0, 1, 2, 3].map(i => ({
  year: i, discount_factor: 1 / 1.08 ** (i + 1), production_kg: i < 2 ? 0 : 1_000_000,
  capital: i < 2 ? 50e6 : 0, fixed_opex: i < 2 ? 0 : 4e6, variable_opex: i < 2 ? 0 : 3e6, by_product_revenue: i < 2 ? 0 : 1e6,
  cost: i < 2 ? 50e6 : 6e6,
}))

const escalation = {
  cost_base_year: 2026, source: 'openpytea data/cepci_values.csv (1990-2024) + GEX-supplied years',
  lines: [
    { name: 'Unit A', basis: 'QUOTE', source: 'quote QA', stated_amount: 14e6, currency: 'EUR', price_year: 2024, price_year_stated: true,
      index_price_year: { year: 2024, value: 800, kind: 'PUBLISHED' },
      index_cost_base: { year: 2026, value: 834.6, kind: 'FORWARD', ref_id: '317b8568abc' }, factor: 1.04325, fx: null,
      amount: 14_605_500 },
    { name: 'Unit B', basis: 'QUOTE', source: 'catalogue', stated_amount: 5e6, currency: 'EUR', price_year: 2026, price_year_stated: false,
      index_price_year: { year: 2026, value: 834.6, kind: 'FORWARD', ref_id: '317b8568abc' },
      index_cost_base: { year: 2026, value: 834.6, kind: 'FORWARD', ref_id: '317b8568abc' }, factor: 1, fx: null, amount: 5e6 },
  ],
  series: [{ year: 2016, value: 541.7, kind: 'PUBLISHED' }, { year: 2024, value: 800, kind: 'PUBLISHED' },
    { year: 2026, value: 834.6, kind: 'FORWARD', ref_id: '317b8568abc', low: 749.2, high: 925.8 }],
  construction: null, construction_reason: 'No construction start recorded: the schedule card has no FID target date.',
}

const run: any = {
  claim_id: 'CLM-MBC-abc', project_id: 'proj_TEST_x', engine: 'openpytea', engine_version: '3.2.3', lcop: 12.5,
  created_at: '2026-11-20T14:00:00', run_by: 'cfo', report: { ref: 'GEX-TEA-abc-1234abcd' }, state: 'submitted',
  tea_inputs: {
    request: { quote_plant: { equipment: [{ name: 'Unit A', installed_cost: 14e6, cost_year: 2024, source: 'quote QA' },
      { name: 'Unit B', installed_cost: 5e6, source: 'catalogue' }], variable_opex: {}, loc_factor: 1, contingency: 0.1 } },
    defaults_used: [],
    analysis: {
      cost_basis: { cost_year: 2026, currency: 'EUR', cepci_basis: 'CEPCI 2026 (Gabillon forward, row 317b8568)',
        fx: { pair: 'USD->EUR', rate: 0.924, source: 'ECB reference rate, 2024 average' },
        cepci_forward: { year: 2026, value: 834.6, low: 749.2, high: 925.8, ref_id: '317b8568abc' } },
      escalation,
      breakdown: {
        currency: 'EUR', discount_rate: 0.08, plant_utilization: 0.9, project_lifetime: 4, location_factor: 1,
        production_kg_per_year_full: 1_000_000,
        capital_costs: { isbl: 19.6e6, osbl: 0, design_and_engineering: 5.9e6, contingency: 2e6, fixed_capital: 27.5e6, working_capital: 4e6 },
        equipment: [{ name: 'Unit A', category: 'Vendor quote', cost_year: 2024, target_year: 2026, purchased_cost: 14_605_500, direct_cost: 14_605_500 },
          { name: 'Unit B', category: 'Vendor quote', cost_year: 2026, target_year: 2026, purchased_cost: 5e6, direct_cost: 5e6 }],
        variable_opex: { streams: {}, total: 3e6 }, fixed_opex: { components: { maintenance: 4e6 }, total: 4e6 },
        per_kg: { capital: 6.0, variable: {}, fixed: { maintenance: 7.0 }, by_product_credit: -0.5, levelized_cost: 12.5, check: 0 },
        years, note: 'Pre-tax, unfinanced.',
      },
      sensitivity: { tornado: [] },
      index_band: { applies: false, reason: 'n/a', not_covered: [] },
      market_reference: { applies: true, model: 'Gabillon two-factor (PF engine)', molecule: 'PRODUCT_X', calibration_status: 'SEED',
        n_observations: 0, unit: 'EUR/kg', spot: 0.8, long_term_equilibrium: 0.8, capex_floor: 0.6, half_life_months: 12.8,
        levelised_price: 0.716, required_price: 12.5, difference: 11.784, basis: 'levelised', standing: 'SEED',
        floor_source: "The PF engine's seeded parameter (SEED_PARAMS), not this project's cost.", circular: false,
        circular_reason: 'seeded', entered_price: { price: 1.2, unit: 'EUR/kg', source: 'cost basis v2: expected selling price' },
        by_products: [], by_products_note: 'This run records no by-product.',
        years: [{ year: 2, operating_year: 1, price_nominal: 0.834, price_real: 0.826 }, { year: 3, operating_year: 2, price_nominal: 0.842, price_real: 0.817 }] },
    },
  },
}

const published = (claim: string) => ({
  project_id: 'proj_TEST_x', disclosure: 'RETURNS_SHARE', published_none: null, people: {},
  published: {
    identity: { version_id: 'v1', case_name: 'Base', version_number: 2, published_at: '2026-11-25T10:00:00', published_by: 'cfo', chain_traced: true },
    review: { needs_review: false, changes: [] }, terms: {}, source_versions: {}, remaining_assumptions: [], withheld: [],
    tea_claim_id: claim, discount_rates: { project_wacc_after_tax: 0.0693, cost_of_equity: 0.12, cost_of_equity_basis: 'stated' },
    figures: { npv_unlevered_eur: -157_286_494.6, npv_levered_eur: -129_044_119.3, unlevered_irr: -0.0996, levered_irr: -0.2007,
      payback_years: null, equity_payback_years: null, idc_eur: 0, debt_eur: 113_916_354,
      flows: { unlevered: [-175e6, 1.5e6, 1.5e6], levered: [-61e6, -10e6, 1e6] },
      schedule: [{ year: 1, revenue: 54e6, opex: 52.4e6, ebitda: 1.6e6, depreciation: 8.8e6, interest: 6.8e6, tax_unlevered: 0, tax_levered: 0,
        net_income: -14e6, fcf_unlevered: 1.6e6, fcf_equity: -10.2e6 }] },
  },
})

function withQuery(ui: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return <QueryClientProvider client={qc}>{ui}</QueryClientProvider>
}

afterEach(() => { vi.restoreAllMocks() })

describe('Cost escalation (B1)', () => {
  it('shows each line as stored and says when a price year was not stated', () => {
    render(<CostEscalation esc={escalation} ccy="EUR" />)
    const t = screen.getByTestId('escalation-lines')
    expect(within(t).getByText('not stated → 2026')).toBeInTheDocument()
    expect(within(t).getByText('14.61')).toBeInTheDocument()            // the run's stored amount
    expect(screen.getByTestId('construction-none')).toHaveTextContent('FID target date')
    expect(screen.getByTestId('chart-index')).toBeInTheDocument()
  })

  it('never recomputes a stored figure: an altered amount is shown as stored', () => {
    const altered = { ...escalation, lines: [{ ...escalation.lines[0], amount: 99_000_000 }] }
    render(<CostEscalation esc={altered} ccy="EUR" />)
    const row = within(screen.getByTestId('escalation-lines')).getByText('Unit A').closest('tr')!
    expect(row.lastElementChild).toHaveTextContent('99.00')                // not 14 × 1.04325
  })

  it('shows construction as a disclosure when dated', () => {
    const c = { ...escalation, construction: {
      fid_target_date: '2027-03-31', cost_base_year: 2026, index_cost_base: { year: 2026, value: 834.6 },
      years: [{ year: 0, calendar_year: 2027, spend_share: 0.3, index: { value: 853.3, kind: 'FORWARD', ref_id: 'r27' }, factor: 1.0224,
        capital_cost_base: 30e6, capital_escalated: 30.67e6 }],
      fixed_capital_cost_base: 30e6, fixed_capital_escalated: 30.67e6, working_capital_not_escalated: 4e6, cod_year: 2029,
      cod_basis: 'first production year', forecast_cod_date: null, forecast_cod_matches: null, note: 'Disclosure only: unchanged.' } }
    render(<CostEscalation esc={c} ccy="EUR" />)
    expect(screen.getByTestId('construction')).toHaveTextContent('Disclosure only')
    expect(screen.getByTestId('construction')).toHaveTextContent('30.67')
  })
})

describe('Gabillon (B2) and labels', () => {
  it('states the floor source, the entered price, and draws the forward curve only', () => {
    render(<TeaRunReport b={run} />)
    fireEvent.click(screen.getByRole('tab', { name: 'Cost index and market reference' }))
    expect(screen.getByText(/seeded parameter/)).toBeInTheDocument()
    expect(screen.getByText('cost basis v2: expected selling price')).toBeInTheDocument()
    expect(screen.getByTestId('entered-price-line')).toBeInTheDocument()
    expect(screen.queryByTestId('gabillon-circular')).toBeNull()
    expect(screen.getByText(/Forward curve only/)).toBeInTheDocument()
  })

  it('warns above the chart when the curve is anchored on this run\'s own cost', () => {
    const c = structuredClone(run)
    c.tea_inputs.analysis.market_reference.circular = true
    c.tea_inputs.analysis.market_reference.circular_reason = 'The curve is not independent evidence of price.'
    render(<TeaRunReport b={c} />)
    fireEvent.click(screen.getByRole('tab', { name: 'Cost index and market reference' }))
    expect(screen.getByTestId('gabillon-circular')).toHaveTextContent('not independent')
  })

  it('calls by-product sales revenue, never a credit', () => {
    const { container } = render(<TeaRunReport b={run} />)
    expect(screen.getByText('By-product revenue')).toBeInTheDocument()
    expect(container.textContent).not.toMatch(/credit/i)
  })
})

describe('Returns, read from the financing view', () => {
  const mockFetch = (body: any, status = 200) => vi.spyOn(globalThis, 'fetch').mockResolvedValue(
    new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } }))

  it('shows NPV, IRR and tax of the version citing this run, with no hurdle and no verdict', async () => {
    mockFetch(published('CLM-MBC-abc'))
    const { container } = render(withQuery(<TeaRunReport b={run} />))
    fireEvent.click(screen.getByRole('tab', { name: 'Returns' }))
    const fig = await screen.findByTestId('returns-figures')
    expect(within(fig).getByText('(157.29)')).toBeInTheDocument()          // brackets, the stored figure
    expect(within(fig).getByText('(9.96)%')).toBeInTheDocument()
    expect(screen.getByTestId('returns-schedule')).toBeInTheDocument()
    expect(screen.getAllByTestId('chart-cash-flow').length).toBe(2)
    expect(container.textContent).not.toMatch(/hurdle|clears|meets|does not meet|shortfall|spread/i)
  })

  it('does not show another run\'s returns', async () => {
    mockFetch(published('CLM-MBC-other'))
    render(withQuery(<TeaRunReport b={run} />))
    fireEvent.click(screen.getByRole('tab', { name: 'Returns' }))
    expect(await screen.findByTestId('returns-other-run')).toHaveTextContent('CLM-MBC-other')
    expect(screen.queryByTestId('returns-figures')).toBeNull()
  })

  it('tells a reader without rights only that', async () => {
    mockFetch({ detail: { code: 'RETURNS_NOT_SHARED' } }, 403)
    render(withQuery(<TeaRunReport b={run} />))
    fireEvent.click(screen.getByRole('tab', { name: 'Returns' }))
    expect(await screen.findByTestId('returns-refused')).toHaveTextContent('Verify your rights and permissions status.')
  })
})

describe('Committee print', () => {
  it('prints every tab as a numbered section, then the basis of preparation, with the reference in the footer', () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(JSON.stringify(published('CLM-MBC-abc')), { status: 200 }))
    const print = vi.spyOn(window, 'print').mockImplementation(() => {})
    render(withQuery(<TeaRunReport b={run} />))
    fireEvent.click(screen.getByRole('button', { name: 'Print' }))
    expect(print).toHaveBeenCalled()
    const p = screen.getByTestId('committee-print')
    const heads = Array.from(p.querySelectorAll('h2')).map(h => h.textContent)
    expect(heads).toEqual(['1. Summary', '2. Capital cost and escalation', '3. Operating cost', '4. Cost by year',
      '5. Sensitivity', '6. Cost index and market reference', '7. Returns', '8. Basis of preparation'])
    expect(p.querySelector('style')?.textContent).toMatch(/size: A4[\s\S]*GEX-TEA-abc-1234abcd[\s\S]*counter\(page\)/)
    expect(within(p).getByTestId('basis-of-preparation')).toHaveTextContent('No Monte Carlo')
  })
})

describe('Source guards', () => {
  const src = ['TeaRunReport.tsx', 'TeaReportSections.tsx', 'TeaCharts.tsx']
    .map(f => readFileSync(resolve(__dirname, '..', f), 'utf8')).join('\n')

  it('names no fuel: everything works for any catalogue product', () => {
    expect(src).not.toMatch(/\b(E_METHANOL|E_NH3|E_NG|SAF|HVO|H2|NH3)\b/)             // catalogue keys (an <h2> tag is not one)
    expect(src).not.toMatch(/\b(hydrogen|methanol|ammonia|oxygen)\b/i)
  })

  it('carries no Monte Carlo and no hurdle test', () => {
    expect(src).not.toMatch(/monte-carlo|\/simulate|hurdle_test|clears/i)
  })
})
