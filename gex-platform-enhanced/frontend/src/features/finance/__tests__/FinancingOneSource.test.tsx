// The Capital Stack and the Debt Waterfall read the calculation chain only (JML, 24 Nov 2026).
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/contexts/ProjectContext', () => ({ useSelectedProject: () => ({ selectedProjectId: 'P' }) }))
vi.mock('@/hooks/useVisibleProjects', () => ({ useVisibleProjects: () => ({ projects: [{ id: 'P', name: 'North Sea', capex_eur: 250e6 }] }) }))
vi.mock('@/lib/decisionPolicy', () => ({ judge: () => 'NO_POLICY', outcomeTone: () => '', policyLine: () => 'no approved value',
  MESSAGES: { NO_POLICY: 'no approved value' }, useDecisionTests: () => ({ data: undefined }) }))

import { CapitalStack } from '../CapitalStack'
import { DebtCashflowWaterfall } from '../DebtCashflowWaterfall'

const here = (f: string) => readFileSync(resolve(__dirname, '..', f), 'utf8')

const PUBLISHED = {
  identity: { version_id: 'v', case_name: 'Base case', version_number: 2, published_at: '2026-11-25T10:00:00+00:00',
    published_by: 'u1', chain_traced: true },
  review: { needs_review: false, changes: [] },
  figures: { fci_eur: 270e6, idc_eur: 9e6, debt_eur: 175.5e6, grant_eur: 0, equity_at_fid_eur: 103.5e6,
    construction: [{ period: 0, capex: 270e6, debt_draw: 175.5e6, equity: 103.5e6, grant: 0, idc: 9e6 }],
    debt_metrics: { dscr_min: 1.31, dscr_avg: 1.42, llcr: 1.5, dscr_by_year: [
      { operating_year: 1, cfads_eur: 20e6, debt_service_eur: 15e6, dscr: 1.33 }] } },
  terms: { interest_rate: 0.06, debt_tenor_years: 15 },
  source_versions: { tea_base_case: { claim_id: 'CLM-MBC-6c2bc77c3e', review_basis: 'INDEPENDENT' }, financing_case: { version_number: 2 } },
  remaining_assumptions: [], withheld: [],
}

function mount(screenEl: JSX.Element, view: object) {
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(view), { status: 200 })))
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter>{screenEl}</MemoryRouter></QueryClientProvider>)
}
afterEach(() => vi.unstubAllGlobals())

describe('one financing source', () => {
  it('neither screen reads the project record, a dataset, or computes its own case', () => {
    for (const f of ['CapitalStack.tsx', 'DebtCashflowWaterfall.tsx']) {
      const src = here(f).replace(/\/\*\*[\s\S]*?\*\//g, '')          // the header explains what was removed
      expect(src).toContain('useFinancingView')
      for (const banned of ['capex_eur', '560_000_000', 'finance-model', 'useProjectDataset', 'blendedWacc', '* 0.']) {
        expect(src, `${f} contains ${banned}`).not.toContain(banned)
      }
    }
  })

  it('the Capital Stack shows the published sources and uses, not the record CAPEX', async () => {
    mount(<CapitalStack />, { project_id: 'P', disclosure: 'RETURNS_SHARE', published: PUBLISHED, published_none: null, people: { u1: { name: 'Lisa Friedrich', organisation: 'HamburgOne.com' } } })
    await waitFor(() => expect(screen.getByTestId('sources-and-uses')).toBeInTheDocument())
    expect(screen.getByTestId('sources-and-uses')).toHaveTextContent('270.0')
    expect(screen.getByTestId('sources-and-uses')).toHaveTextContent('TEA CLM-MBC-6c2bc77c3e')
    expect(screen.queryByText(/250/)).toBeNull()
    expect(screen.getByTestId('published-status')).toHaveTextContent('Lisa Friedrich, HamburgOne.com')
    expect(screen.queryByTestId('working-cases')).toBeNull()                  // a lender sees no owner case
  })

  it('the Debt Waterfall shows the stored debt service and says what is not modelled', async () => {
    mount(<DebtCashflowWaterfall />, { project_id: 'P', disclosure: 'RETURNS_SHARE', published: PUBLISHED, published_none: null, people: {} })
    await waitFor(() => expect(screen.getByTestId('dscr-by-year')).toBeInTheDocument())
    expect(screen.getByTestId('dscr-by-year')).toHaveTextContent('1.33x')
    expect(screen.getByTestId('not-modelled')).toHaveTextContent('DSRA')
  })

  it('with nothing published, the owner sees why and each case with its one standing', async () => {
    mount(<DebtCashflowWaterfall />, { project_id: 'P', disclosure: 'OWNER', published: null,
      published_none: 'No returns version has been published from the calculation chain.', people: {},
      working_cases: [{ version_id: 'f1', case_id: 'c', version_number: 1, status: 'ELIGIBLE', saved_at: '2026-11-18 12:12:18+00:00',
        saved_by: 'u1', tea_claim_id: 'CLM-MBC-0fa58f34bd', fci_eur: 175e6, debt_eur: 114e6, grant_eur: 0, interest_rate: 0.06,
        debt_tenor_years: 15, uses_total_eur: null, terms: null, tea_run: null, funding: null,
        standing: { standing: 'NOT_ELIGIBLE', reasons: ['Cites TEA run CLM-MBC-0fa58f34bd, which is superseded.'] } }] })
    await waitFor(() => expect(screen.getByTestId('nothing-published')).toBeInTheDocument())
    expect(screen.getByTestId('case-NOT_ELIGIBLE')).toHaveTextContent('superseded')
    expect(screen.queryByText(/^ELIGIBLE$/)).toBeNull()                       // the stored word is never shown
    expect(screen.queryByTestId('dscr-by-year')).toBeNull()
  })
})

import { capacityText, declaredDiffers, declaredLine } from '@/lib/projectFigures'

describe('a project figure carries its source; the declared one is never the plant figure', () => {
  const p = { capex_eur: 270e6, capacity_mtpd: 137, declared: { capex_eur: 250e6, capacity_mtpd: 120 },
    capex_source: { kind: 'TEA_RUN', value: 270e6, ref: 'x', label: 'TEA x fixed capital' },
    capacity_source: { kind: 'COST_BASIS', value: 137, ref: 'y', label: 'cost basis v1', t_per_year: 50000 } } as never
  it('states the nameplate from the cost basis and names the declared figures it replaces', () => {
    expect(capacityText(p)).toBe('50,000 t/yr nameplate (137.0 t/day)')
    expect(declaredDiffers(p)).toBe(true)
    expect(declaredLine(p)).toBe('Declared at onboarding, no source, not used: CAPEX EUR 250M, 120 t/day.')
  })
  it('a project with only its record says nothing about a difference', () => {
    const r = { capex_eur: 185e6, capacity_mtpd: 28, declared: { capex_eur: 185e6, capacity_mtpd: 28 },
      capex_source: { kind: 'PROJECT_RECORD' }, capacity_source: { kind: 'PROJECT_RECORD' } } as never
    expect(declaredDiffers(r)).toBe(false)
  })
})
