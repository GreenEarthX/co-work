/**
 * A contract confirmed by both parties is shown as binding, and no quality is invented for it
 * (27 Nov 2026, found filming the India demo: "Pending signature" and "ISCC-aligned marine fuel quality").
 */
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/api', () => ({ contractsAPI: { list: async () => ({ contracts: [{
  id: 'c1', contract_id_external: 'GEX-TB-2026-000093', project_id: 'p1', project_name: 'Kutch e-Methanol Demo',
  counterparty: 'TEST — Arabian Sea Methanol Buyer Demo', molecule: 'e-Methanol', volume_mtpd: 1.65,
  price_eur_kg: 1.09, start_date: '2029-01-01', end_date: '2038-12-31', tenor_years: 10, status: 'confirmed' }] }) } }))
vi.mock('@/contexts/UserRoleContext', () => ({ useUserRole: () => ({ role: { company_name: 'TEST Producer',
  company_type: 'PRODUCER', business_function: 'EXECUTIVE' }, sessionTier: 'authenticated' }) }))
vi.mock('@/hooks/useVisibleProjects', () => ({ useVisibleProjects: () => ({ projects: [], isLoading: false }) }))

import { ContractsPage } from '../ContractsPage'

describe('Contracts', () => {
  it('shows a contract both parties confirmed as binding, with no assumed quality', async () => {
    render(<MemoryRouter><ContractsPage /></MemoryRouter>)
    expect(await screen.findByText('Confirmed by both parties')).toBeInTheDocument()
    expect(screen.queryByText(/ISCC-aligned/)).toBeNull()
    expect(screen.getAllByText(/Quality not recorded on the contract/).length).toBeGreaterThan(0)
  })
})
