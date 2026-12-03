/**
 * T6 — the login page's molecule count is the length of the list it names
 * (it once said "4 Fuel Molecules" beside a sentence naming five).
 */
import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { FUEL_MOLECULES, LoginPage, loginErrorText } from '../LoginPage'

vi.mock('@/contexts/UserRoleContext', () => ({
  useUserRole: () => ({ login: vi.fn(), continueAsGuest: vi.fn() }),
}))

describe('LoginPage fuel molecules', () => {
  it('counts exactly the molecules it names', () => {
    render(<MemoryRouter><LoginPage /></MemoryRouter>)

    const count = screen.getByText('Fuel Molecules').previousElementSibling
    expect(count).toHaveTextContent(String(FUEL_MOLECULES.length))
    expect(FUEL_MOLECULES).toHaveLength(5)

    const sentence = screen.getByText(/Bankability assessment, capital structuring, and compliance/)
    for (const molecule of FUEL_MOLECULES) expect(sentence).toHaveTextContent(molecule)
    expect(sentence.textContent).not.toMatch(/\s,/)
  })
})

// A correct password on an account that is not ACTIVE yet is refused with 403
// and an OBJECT detail ({error, account_state, reason}). The page rendered that
// object as a React child, threw, and left a blank screen (2026-11-03).
describe('LoginPage refusals', () => {
  afterEach(() => vi.unstubAllGlobals())

  function submitWith(status: number, body: unknown) {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(body), { status })))
    const { container } = render(<MemoryRouter><LoginPage /></MemoryRouter>)
    fireEvent.change(container.querySelector('input[type="email"]')!, { target: { value: 'applicant@example.com' } })
    fireEvent.change(container.querySelector('input[placeholder="••••••••"]')!, { target: { value: 'a long enough passphrase' } })
    fireEvent.click(container.querySelector('button[type="submit"]')!)
  }

  it('shows the reason when the account is not active yet (403, object detail)', async () => {
    submitWith(403, { detail: { error: 'account_not_active', account_state: 'PENDING', reason: 'This account is not yet active.' } })
    expect(await screen.findByText('This account is not yet active.')).toBeInTheDocument()
    expect(screen.getByText('Welcome back')).toBeInTheDocument()
  })

  it('still shows a plain-string refusal (401)', async () => {
    submitWith(401, { detail: 'Invalid credentials' })
    expect(await screen.findByText('Invalid credentials')).toBeInTheDocument()
  })
})

describe('loginErrorText', () => {
  it('reads string and object refusals, and nothing else', () => {
    expect(loginErrorText({ detail: 'Invalid credentials' })).toBe('Invalid credentials')
    expect(loginErrorText({ detail: { error: 'account_not_active', reason: 'Not yet active.' } })).toBe('Not yet active.')
    expect(loginErrorText({ detail: { error: 'account_not_active' } })).toBe('account_not_active')
    expect(loginErrorText({ detail: { account_state: 'PENDING' } })).toBeNull()
    expect(loginErrorText(null)).toBeNull()
  })
})

// P3.3 (25 Nov 2026): the demo list is a development convenience. A production build shows no
// list and carries no password; the accounts themselves stay in the database (docs/DEMO_ACCOUNTS.md).
describe('LoginPage demo sign-ins', () => {
  afterEach(() => { vi.unstubAllEnvs(); vi.resetModules() })

  it('lists the demo accounts in a development build and fills the shared password', async () => {
    const { container } = render(<MemoryRouter><LoginPage /></MemoryRouter>)
    fireEvent.click(await screen.findByText('Lisa Friedrich'))
    expect(container.querySelector('input[type="email"]')).toHaveValue('lisa.friedrich@hamburgone.com')
    expect(container.querySelector('input[placeholder="••••••••"]')).toHaveValue('demo1234')
  })

  it('shows no list and no password in a production build', async () => {
    vi.stubEnv('DEV', false)
    vi.stubEnv('PROD', true)
    vi.resetModules()
    const { LoginPage: ProdLoginPage, SHOW_DEMO_ACCOUNTS } = await import('../LoginPage')
    expect(SHOW_DEMO_ACCOUNTS).toBe(false)
    const { container } = render(<MemoryRouter><ProdLoginPage /></MemoryRouter>)
    expect(screen.getByText('Welcome back')).toBeInTheDocument()
    expect(screen.queryByText('Demo Accounts')).toBeNull()
    expect(screen.queryByText('Lisa Friedrich')).toBeNull()
    expect(container.textContent).not.toMatch(/demo1234/)
  })

  it('a hosted TEST build with the flag lists the accounts but fills the email only', async () => {
    vi.stubEnv('DEV', false)
    vi.stubEnv('PROD', true)
    vi.stubEnv('VITE_SHOW_DEMO_ACCOUNTS', 'true')
    vi.resetModules()
    const { LoginPage: TestLoginPage } = await import('../LoginPage')
    const { container } = render(<MemoryRouter><TestLoginPage /></MemoryRouter>)
    fireEvent.click(await screen.findByText('Lisa Friedrich'))
    expect(container.querySelector('input[type="email"]')).toHaveValue('lisa.friedrich@hamburgone.com')
    expect(container.querySelector('input[placeholder="••••••••"]')).toHaveValue('')
    expect(container.textContent).not.toMatch(/demo1234/)
  })

  it('never quotes the password in a refusal', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('null', { status: 401 })))
    const { container } = render(<MemoryRouter><LoginPage /></MemoryRouter>)
    fireEvent.change(container.querySelector('input[type="email"]')!, { target: { value: 'someone@example.com' } })
    fireEvent.change(container.querySelector('input[placeholder="••••••••"]')!, { target: { value: 'wrong passphrase' } })
    fireEvent.click(container.querySelector('button[type="submit"]')!)
    expect(await screen.findByText('Invalid credentials.')).toBeInTheDocument()
    vi.unstubAllGlobals()
  })
})
