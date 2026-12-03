// An organisation's notice (alembic 131, India demo E6) is shown beside its name in the top bar,
// e.g. "Illustrative — not affiliated with or endorsed by Macquarie". No notice, no badge.
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { UserRoleProvider } from '@/contexts/UserRoleContext'
import { TopBar } from '@/components/TopBar'

vi.mock('@/features/kyc/kycState', () => ({ initKyc: () => Promise.resolve() }))

function signedInAs(role: Record<string, unknown>) {
  localStorage.setItem('gex_session_tier', 'authenticated')
  localStorage.setItem('gex_user_role', JSON.stringify({
    company_type: 'THIRD_PARTY', service_type: 'BANK', business_function: 'FINANCE_TREASURY',
    user_name: 'TEST Banker', ...role }))
}

const bar = () => render(<UserRoleProvider><MemoryRouter><TopBar /></MemoryRouter></UserRoleProvider>)

beforeEach(() => localStorage.clear())

describe('TopBar organisation notice', () => {
  it('shows the notice beside the company name', () => {
    signedInAs({ company_name: 'Macquarie (illustrative demo account) — Sydney',
      company_notice: 'Illustrative — not affiliated with or endorsed by Macquarie' })
    bar()
    expect(screen.getByText('Macquarie (illustrative demo account) — Sydney')).toBeInTheDocument()
    expect(screen.getByTestId('company-notice')).toHaveTextContent(
      'Illustrative — not affiliated with or endorsed by Macquarie')
  })

  it('shows no badge for an organisation without a notice', () => {
    signedInAs({ company_name: 'HamburgOne.com', company_notice: null })
    bar()
    expect(screen.queryByTestId('company-notice')).toBeNull()
  })
})
