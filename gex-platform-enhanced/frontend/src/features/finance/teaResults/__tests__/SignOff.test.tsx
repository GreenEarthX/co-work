/** WP4 (brief B4): the sign-off block reads the run's review state; no raw enum, GEX approves nothing. */
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { TeaResultsView } from '../TeaResultsPage'

const run = (over: any = {}) => ({ claim_id: 'C', lcop: 5, run_by: 'u1', engine_version: '3', created_at: '2026-12-01T10:00:00Z', report: { ref: 'R' }, inputs_now: { status: 'UNCHANGED' },
  tea_inputs: { request: {}, defaults_used: [], analysis: { cost_basis: { currency: 'USD', cost_year: 2026 }, breakdown: { per_kg: { capital: 1, fixed: {}, variable: {}, by_product_credit: 0, levelized_cost: 5 }, capital_costs: {}, years: [] }, sensitivity: { tornado: [] } } }, ...over })
const r = (o: any) => ({ project: { project_id: 'p', project_name: 'P' }, access: 'OWNER', currency: 'USD', run: run(o), cost_basis: null, version: null, version_note: 'n', basis: null,
  rate: { value: 0.1, basis: 'STATED' }, reference_price: null, revenue_standing: { status: 'x', label: 'x' }, statement: 's', cash_profile_computed: false, segments: [], transfer: null,
  open_items: [], not_computed: {}, people: { u1: { name: 'Ana Preparer', organisation: 'Owner Co' }, u2: { name: 'Ewan Reviewer', organisation: 'Foxwell Survey UK' } } } as any)
const text = (o: any) => { render(<MemoryRouter><TeaResultsView r={r(o)} initialView="committee" /></MemoryRouter>); return screen.getByTestId('sign-off').textContent! }

describe('sign-off block', () => {
  it('names the independent reviewer, the reviewer\'s company and the basis in words', () => {
    const t = text({ approved_by: 'u2', reviewed_by_company: 'Foxwell Survey UK', review_basis: 'INDEPENDENT', reviewed_at: '2026-12-02T09:00:00Z' })
    expect(t).toContain('Ewan Reviewer'); expect(t).toContain('Foxwell Survey UK'); expect(t).toContain('independent review')
    expect(t).not.toContain('INDEPENDENT')
    expect(t).toMatch(/Approved bynot approved/)
  })
  it('says an owner\'s internal review is not independent, never the raw enum', () => {
    const t = text({ approved_by: 'u2', review_basis: 'OWNER_INTERNAL' })
    expect(t).toContain("the owner's internal review, not independent"); expect(t).not.toContain('OWNER_INTERNAL')
  })
  it('a review with no recorded basis says so', () => { expect(text({ approved_by: 'u2' })).toContain('basis not recorded') })
  it('no review reads "not reviewed"', () => { expect(text({})).toContain('not reviewed') })
  it('a superseded run says so', () => { expect(text({ state: 'superseded' })).toContain('superseded by a later run') })
})
