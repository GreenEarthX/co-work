/**
 * The contract close path renders for a party with no project in view (a buyer) and for a project with no gate
 * readout (27 Nov 2026: the page crashed for the buyer and rendered nothing for the producer, so neither could
 * confirm a contract).
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

const visible = vi.hoisted(() => ({ projects: [] as unknown[] }))
vi.mock('@/contexts/ProjectContext', () => ({ useSelectedProject: () => ({ selectedProjectId: null }) }))
vi.mock('@/hooks/useVisibleProjects', () => ({ useVisibleProjects: () => ({ projects: visible.projects, isLoading: false }) }))
vi.mock('@/components/AdversarialReviewEntryCard', () => ({ AdversarialReviewEntryCard: () => null }))
vi.mock('@/components/gantt/ProductionRoadmapGantt', () => ({
  ProductionRoadmapGantt: () => { throw new Error('the roadmap needs a gate readout') }, default: () => null }))

import { TraderDashboardPage } from '../TraderDashboardPage'
import { resetMarketPolicy } from '@/lib/marketPolicy'

const CONTRACT = { id: 'c_1', match_id: 'm_1', contract_id_external: 'GEX-TB-2026-000078', molecule: 'e-Methanol',
  volume_mtpd: 1.65, price_eur_kg: 1.09, status: 'pending_confirmation', delivery_terms: 'FCA Kandla',
  payment_terms: '30 days', created_at: '2026-11-27' }

function serve() {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => new Response(JSON.stringify(
    url.endsWith('/market/policy') ? { allowed: ['trade.confirm.request'] }
      : url.endsWith('/market/contracts/mine') ? { contracts: [CONTRACT] }
      : url.endsWith('/market/matches/mine') ? { matches: [] }
      : url.endsWith('/market/rfqs/mine') ? { rfqs: [] } : {}), { status: 200 })))
}

const page = () => render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><TraderDashboardPage /></MemoryRouter>
  </QueryClientProvider>)

afterEach(() => { vi.unstubAllGlobals(); resetMarketPolicy() })

describe('RFQ Management without a project readout', () => {
  it('renders for a buyer that sees no project', async () => {
    visible.projects = []
    serve()
    page()
    expect(await screen.findByText(/GEX-TB-2026-000078/)).toBeTruthy()
    expect(await screen.findByRole('button', { name: 'Confirm for my company' })).toBeTruthy()
  })

  it('renders for a project that carries no gate readout', async () => {
    visible.projects = [{ id: 'proj_TEST' }]
    serve()
    page()
    expect(await screen.findByText(/GEX-TB-2026-000078/)).toBeTruthy()
  })
})
