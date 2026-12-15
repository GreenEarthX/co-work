// The owner's financing cases name the unit of their own amounts, and no unit when there are none (10 Dec 2026:
// an INR project with no case read "M EUR" on the Capital Stack).
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { WorkingCases } from '../FinancingPanels'
import type { WorkingCase } from '../financingView'

const inrCase = {
  version_id: 'fc1', version_number: 1, currency: 'INR', tea_claim_id: 'CLM-MBC-x',
  standing: { standing: 'DRAFT', reasons: [] }, fci_eur: 77.2e6, debt_eur: 54e6, grant_eur: 0,
  interest_rate: 0.095, debt_tenor_years: 12, funding: null, saved_by: 'u1', saved_at: '2026-12-10T10:00:00+00:00',
} as unknown as WorkingCase

const mount = (cases: WorkingCase[]) =>
  render(<MemoryRouter><WorkingCases cases={cases} people={{}} /></MemoryRouter>)

describe('the working cases unit line', () => {
  it('names no currency when no case exists', () => {
    mount([])
    const foot = screen.getByTestId('working-cases-foot')
    expect(foot).not.toHaveTextContent(/EUR|USD|INR/)
    expect(foot).toHaveTextContent('reaches a lender')
  })

  it("names the case's own currency", () => {
    mount([inrCase])
    const foot = screen.getByTestId('working-cases-foot')
    expect(foot).toHaveTextContent('INR')
    expect(foot).not.toHaveTextContent('EUR')
  })
})
