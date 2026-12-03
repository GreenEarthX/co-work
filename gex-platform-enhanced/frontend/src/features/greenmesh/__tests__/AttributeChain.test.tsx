/**
 * GreenMesh · attribute chain (India demo v4 Phase 4). The screen renders the object and nothing else: every link
 * shows its recorded state as the server gives it (never "verified" before production), the premium shows the
 * object's zero in the object's currency, a reference premium is a count with no figure, and a withheld segment
 * shows nothing of its records.
 */
import { render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { AttributeChainView } from '../AttributeChainPage'
import { streamName, type AttributeChain } from '../attributeChain'

const CHAIN: AttributeChain = {
  project: { project_id: 'p_sub' }, currency: 'USD', stage: 'BEFORE_PRODUCTION',
  statement: 'Before production GreenMesh holds no attribute record for this chain.',
  segments: [
    { project_id: 'p_parent', project_name: 'Parent plant', role: 'PARENT', phase: 'development', tea_run: 'CLM-1', cost_basis_version: 1,
      links: [
        { kind: 'INPUT', stream: 'electricity', label: null, origin: { code: 'ON_SITE', label: 'Generated or produced on site' },
          planned: { value: 122.14, unit: 'MWh/day', source: 'TEA run CLM-1', basis: 'per day of operation' },
          attribute: { state: 'NOT_RECORDED', detail: 'Generated on site with no PPA: GEX computes correlation for PPAs only.' } },
        { kind: 'PRODUCT', stream: 'FUEL_A', label: 'Fuel A', planned: { value: 268.03, unit: 't/yr', source: 'cost basis' },
          custody: { periods: 0, closed_periods: 0, lots: 0, lot_kg: 0, allocated_kg: 0 }, tokens: {}, confirmed_trades: [],
          attribute: { state: 'NOT_RECORDED', detail: 'No custody period or lot.' } }] },
    { project_id: 'p_sub', project_name: 'Sub plant', role: 'SUBPROJECT', phase: 'development', tea_run: 'CLM-2', cost_basis_version: 1,
      links: [
        { kind: 'INPUT', stream: 'co2', label: null, origin: { code: 'PURCHASED', label: 'Purchased' },
          planned: { value: 971.6, unit: 't/yr', required: 921.3, source: 'TEA run CLM-2 feedstock balance' },
          attribute: { state: 'NOT_IDENTIFIED', detail: 'No supplier, supply agreement or consignment is on record.' } },
        { kind: 'PRODUCT', stream: 'FUEL_B', label: 'Fuel B', planned: { value: 670.05, unit: 't/yr', source: 'cost basis' },
          custody: { periods: 0, closed_periods: 0, lots: 0, lot_kg: 0, allocated_kg: 0 }, tokens: { UNVERIFIED: 1 },
          confirmed_trades: ['GEX-TB-1'], attribute: { state: 'NOT_RECORDED', detail: 'a token is not an attribute record' } }] },
    { project_id: 'p_other', role: 'SUBPROJECT', withheld: true, detail: "This segment's records are its owner's; not shown to this reader." },
  ],
  mass_balance: { periods: 0, closed_periods: 0, lots: 0, lot_kg: 0, allocated_kg: 0, label: 'Mass balance: nothing to balance before production' },
  evidence: [{ project_id: 'p_sub', key: 'ghg_methodology_memo', label: 'GHG methodology memo', status: 'REJECTED', verified: false,
    note: 'FINDING CR-01: the CO2 supplier is not identified.' }],
  premium: { status: 'PENDING', applied: { value: 0, currency: 'USD' }, label: 'None earned: a premium stays at zero until the attributes are verified.',
    reference: { proposed: 6, in_force: 0, currencies: ['XXX'], label: '6 reference premium(s) proposed, 0 in force; no figure is shown' } },
  rules: [{ rule: 'TEMPORAL_CORRELATION', valid_from: null, valid_to: '2029-12-31' }],
  rules_note: 'Applied only to recorded production.',
  not_built: [{ item: 'Enrolment', detail: 'not built' }],
}

const view = () => render(<MemoryRouter><AttributeChainView c={CHAIN} /></MemoryRouter>)

describe('GreenMesh attribute chain', () => {
  it('shows each link with the state the server gives it, never verified', () => {
    view()
    const power = screen.getByTestId('link-INPUT-electricity')
    expect(within(power).getByText('Not recorded')).toBeInTheDocument()
    expect(within(power).getByText(/Planned 122.1 MWh\/day/)).toBeInTheDocument()
    expect(within(screen.getByTestId('link-INPUT-co2')).getByText('Not identified')).toBeInTheDocument()
    expect(screen.queryByText('Verified')).toBeNull()                 // 'unverified' tokens are shown as such
    expect(screen.getByTestId('statement')).toHaveTextContent('Before production')
  })

  it('names products by the catalogue label and streams readably', () => {
    view()
    expect(within(screen.getByTestId('link-PRODUCT-FUEL_B')).getByText('Fuel B')).toBeInTheDocument()
    expect(streamName({ label: null, stream: 'co2' })).toBe('CO2')
    expect(streamName({ label: null, stream: 'carbon_input' })).toBe('Carbon input')
  })

  it("shows the premium as the object's zero in its currency and the reference as a count only", () => {
    view()
    const p = screen.getByTestId('premium')
    expect(p).toHaveTextContent('0')
    expect(p).toHaveTextContent('USD applied · pending')
    expect(p).toHaveTextContent('6 reference premium(s) proposed, 0 in force; no figure is shown')
  })

  it("lists the reviewer's note as recorded and withholds a segment it may not read", () => {
    view()
    expect(within(screen.getByTestId('evidence')).getByText(/FINDING CR-01/)).toBeInTheDocument()
    expect(screen.getByText(/not shown to this reader/)).toBeInTheDocument()
    expect(screen.queryByText('p_other', { exact: false })).toBeInTheDocument()
  })
})
