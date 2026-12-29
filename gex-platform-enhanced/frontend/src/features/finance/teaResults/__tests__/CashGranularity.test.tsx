/**
 * WP4 part 2 (brief B3): year / month / week cash flow, capital recovery on three bases, utilisation above 100 %.
 * The screen draws the stored annual figures; the sub-annual view only spreads them evenly and says so.
 */
import { fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { TeaResultsView } from '../TeaResultsPage'
import type { TeaResults } from '../api'

const RUN = { claim_id: 'CLM-1', lcop: 5.26, run_by: 'u', engine_version: '3.2.3', created_at: '2026-12-01T10:00:00Z', report: { ref: 'R' }, inputs_now: { status: 'UNCHANGED' },
  tea_inputs: { request: {}, defaults_used: [], analysis: { cost_basis: { currency: 'USD', cost_year: 2026 },
    breakdown: { per_kg: { capital: 3, fixed: {}, variable: {}, by_product_credit: 0, levelized_cost: 5.26 }, capital_costs: {}, years: [] },
    sensitivity: { base_lcop: 5.26, tornado: [
      { parameter: 'utilization', label: 'Utilisation', low_input: 0.8, base_input: 0.9, high_input: 1.1, low_lcop: 6, high_lcop: 4.9, range_basis: '±0.1' },
      { parameter: 'installed_cost', label: 'Installed cost', low_input: 8e6, base_input: 10e6, high_input: 12e6, low_lcop: 4, high_lcop: 6, range_basis: '±20 %' }] } } } }
const CP = { periods: [0, 1, 2, 3], discounted: [-6e6, -6e6, 2e6, 3e6], cumulative: [-6e6, -18e6, -14e6, -8e6], cumulative_discounted: [-6e6, -11e6, -9e6, -6e6],
  peak_requirement: { value: 18e6, period: 1 }, payback_undiscounted_years: null, payback_discounted_years: null }
const r = (): TeaResults => ({ project: { project_id: 'p', project_name: 'P' }, access: 'OWNER', currency: 'USD', run: RUN, cost_basis: null,
  version: { identity: { case_name: 'c', version_number: 1 }, currency: 'USD', results: { npv_unlevered_eur: -1e6, unlevered_irr: null,
    flows: { first_period: 0, unlevered: [-6e6, -12e6, 4e6, 6e6] }, timeline: [], cash_profile: CP, timing: { operating_life_years: 3 } } },
  version_note: null, basis: null, rate: { value: 0.1, basis: 'STATED' }, reference_price: null, revenue_standing: { status: 'x', label: 'x' }, statement: 's',
  cash_profile_computed: true, segments: [], transfer: null, open_items: [], not_computed: { consolidated_levelised_cost: 'n', one_way_curves: 'n' }, people: {} } as any)
const open = (tab: string) => { render(<MemoryRouter><TeaResultsView r={r()} /></MemoryRouter>); fireEvent.click(screen.getByRole('tab', { name: tab })) }

describe('cash flow granularity', () => {
  it('opens on the year view with no spread note', () => {
    open('Cash flow and returns')
    expect(screen.queryByTestId('sub-annual')).toBeNull(); expect(screen.queryByTestId('spread-note')).toBeNull()
  })
  it('month view draws 12 intervals per year of the range and says each annual figure is spread evenly', () => {
    open('Cash flow and returns'); fireEvent.click(screen.getByRole('button', { name: 'Month' }))
    expect(screen.getAllByTestId('sub-bar')).toHaveLength(4 * 12)
    expect(screen.getByTestId('spread-note').textContent).toMatch(/spread evenly over 12 months/)
  })
  it('week view is 52 per year, opens on the first five years, and the range can be narrowed', () => {
    open('Cash flow and returns'); fireEvent.click(screen.getByRole('button', { name: 'Week' }))
    expect(screen.getAllByTestId('sub-bar')).toHaveLength(4 * 52)
    fireEvent.change(screen.getByLabelText('To year'), { target: { value: '1' } })
    expect(screen.getAllByTestId('sub-bar')).toHaveLength(2 * 52)
    expect(screen.getByTestId('spread-note').textContent).toMatch(/52 equal weeks/)
  })
  it('the discounted view says it carries that year\'s discount factor', () => {
    open('Cash flow and returns'); fireEvent.click(screen.getByRole('button', { name: /Discounted at/ })); fireEvent.click(screen.getByRole('button', { name: 'Month' }))
    expect(screen.getByTestId('spread-note').textContent).toMatch(/discount factor/)
  })
})

describe('capital recovery on three bases', () => {
  it('lists discounted, undiscounted and fixed-capital-only; the last is not computed, never filled', () => {
    open('Cash flow and returns')
    const t = within(screen.getByTestId('returns-table'))
    expect(t.getByText('Capital recovery, discounted')).toBeTruthy()
    expect(t.getByText('Capital recovery, undiscounted, all project flows')).toBeTruthy()
    const row = t.getByText('Capital recovery, undiscounted, fixed capital only').closest('tr')!
    expect(row.textContent).toContain('Not computed')
  })
})

describe('utilisation above 100 % of nameplate', () => {
  it('is listed, not dropped, and said to be shown as the engine returned it', () => {
    open('Sensitivity')
    const note = screen.getByTestId('over-nameplate')
    expect(note.textContent).toMatch(/Utilisation.*above 100 % of nameplate/)
    expect(note.textContent).toContain('110')
    expect(within(screen.getByTestId('tornado')).getAllByText('Utilisation').length).toBeGreaterThan(0)   // still listed, not dropped
  })
})
