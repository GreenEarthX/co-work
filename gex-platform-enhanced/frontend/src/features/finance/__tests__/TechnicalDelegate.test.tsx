/**
 * Delegated technical edit on the Calculation chain screen (India demo E2, 27 Nov 2026).
 * A delegate sees who it works for and its own cost bases by name, never the financial plans; the owner
 * sees the delegation panel, with the grant form only when the server says it may manage.
 */
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/contexts/ProjectContext', () => ({
  useSelectedProject: () => ({ selectedProjectId: 'proj_TEST_india', setSelectedProjectId: vi.fn() }),
}))

import { CalculationChain } from '../CalculationChain'

const CB = { version_id: 'v1', version_number: 1, molecule: 'H2', saved_by: 'u_epc', content_sha256: 'a'.repeat(64),
  configuration: { capacity_factor: 0.34 },
  result: { product: { nameplate_t_per_year: 796 }, capex: { total_capex_eur: 1 }, opex: { total_annual_opex_eur: 1 } } }
const PEOPLE = { u_epc: { name: 'TEST Engineer', organisation: 'Coastal EPC Demo' } }

function chain(viewer: Record<string, unknown>, extra: Record<string, unknown> = {}) {
  return { project_id: 'proj_TEST_india', project_name: 'Kutch Solar Hydrogen Demo', cost_bases: [CB],
    tea_base_cases: [], financing_cases: [], returns_versions: [], people: PEOPLE, viewer, ...extra }
}

function stub(routes: Record<string, unknown>) {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    const hit = Object.entries(routes).find(([k]) => String(url).includes(k))
    return new Response(JSON.stringify(hit ? hit[1] : {}), { status: 200 })
  }))
}

function renderScreen() {
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><CalculationChain /></MemoryRouter></QueryClientProvider>)
}

afterEach(() => vi.unstubAllGlobals())

describe('Calculation chain, technical delegate', () => {
  it('a delegate sees whose record it edits, its versions by name, and no financial plans', async () => {
    stub({ '/technical-delegates': {}, '/calculation-chain/proj_TEST_india': chain(
      { is_owner: false, is_technical_delegate: true }, { withheld: 'Financing and returns are the owner\'s.' }) })
    renderScreen()
    expect(await screen.findByTestId('delegate-banner')).toHaveTextContent(/engineer its owner delegated/)
    expect(screen.getByText(/saved by TEST Engineer, Coastal EPC Demo/)).toBeInTheDocument()
    expect(screen.getByTestId('financial-plans-withheld')).toBeInTheDocument()
    expect(screen.queryByTestId('technical-delegates')).toBeNull()
  })

  it('the owner sees the delegation panel; the grant form only when the server allows it', async () => {
    stub({
      '/technical-delegates': { delegates: [{ entitlement_id: 'e1', user_id: 'u_epc', granted_by: 'u_exec',
        granted_at: '2026-11-27T09:00:00+00:00', expires_at: null, revoked_at: null, reason: 'EPC', status: 'active' }],
        can_manage: false, people: PEOPLE, rights: 'Save cost bases and run the TEA.' },
      '/subprojects': { parent: null, subprojects: [], can_link: false, can_record_transfer: false, meaning: 'x' },
      '/calculation-chain/proj_TEST_india': chain({ is_owner: true, reads_financial_plans: false },
        { withheld: 'Financing and returns: none.' }),
    })
    renderScreen()
    const panel = await screen.findByTestId('technical-delegates')
    expect(panel).toHaveTextContent('TEST Engineer, Coastal EPC Demo')
    expect(screen.queryByText('Grant technical edit')).toBeNull()
    expect(screen.queryByText('Revoke')).toBeNull()
  })
})
