// The GEX administrator buttons and the two read-only parameter screens (20 Nov 2026).
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { UserRoleProvider } from '@/contexts/UserRoleContext'
import { TopBar } from '@/components/TopBar'
import { isPlatformAdmin } from '@/lib/authToken'
import { GabillonParametersPage } from '../GabillonParametersPage'
import { TeaParametersPage } from '../TeaParametersPage'

const SRC = join(dirname(fileURLToPath(import.meta.url)), '..', '..', '..')

vi.mock('@/features/kyc/kycState', () => ({ initKyc: () => Promise.resolve() }))

function signIn(claims: Record<string, unknown>) {
  const token = `e30.${btoa(JSON.stringify({ exp: Math.floor(Date.now() / 1000) + 1800, ...claims })).replace(/=+$/, '')}.sig`
  localStorage.setItem('gex_session_tier', 'authenticated')
  localStorage.setItem('gex_auth_session', JSON.stringify({ token, email: 'a@b.io' }))
}

const bar = () => render(<UserRoleProvider><MemoryRouter><TopBar /></MemoryRouter></UserRoleProvider>)

function answer(body: unknown, status = 200) {
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(body), { status })))
}

beforeEach(() => localStorage.clear())
afterEach(() => vi.unstubAllGlobals())

describe('GEX administrator buttons', () => {
  it('a platform administrator sees Console, Gabillon, TEA parameters and Cost indices', () => {
    signIn({ sub: 'jean-marie_greenearthx_com', is_platform_admin: true })
    expect(isPlatformAdmin()).toBe(true)
    bar()
    const g = screen.getByTestId('gex-admin-buttons')
    for (const t of ['Console', 'Gabillon', 'TEA parameters', 'Cost indices']) expect(within(g).getByText(t)).toBeInTheDocument()
  })

  // 7 Dec 2026: /gex-console/cost-indices had a ROUTE and no link anywhere — neither in the
  // top bar nor in the menu — so the only way to it was to type the URL. A test on the three
  // buttons that existed could not see the fourth screen was missing, because it named them.
  // This one reads App.tsx instead: a staff screen that is routed must be reachable.
  it('every routed /gex-console screen is reachable from the top bar and the menu', () => {
    const app = readFileSync(join(SRC, 'App.tsx'), 'utf-8')
    const routed = [...app.matchAll(/path="(gex-console[^"]*)"/g)].map(m => `/${m[1]}`)
    expect(routed.length).toBeGreaterThan(1)

    const topBar = readFileSync(join(SRC, 'components/TopBar.tsx'), 'utf-8')
    const menu = readFileSync(join(SRC, 'config/menuArchitecture.ts'), 'utf-8')
    for (const path of routed) {
      expect(topBar, `${path} is routed but has no top-bar button`).toContain(`"${path}"`)
      expect(menu, `${path} is routed but is in no menu item`).toContain(`'${path}'`)
    }
  })

  it('any other account sees none of them', () => {
    signIn({ sub: 'cfo_hamburgone_com', is_platform_admin: false })
    expect(isPlatformAdmin()).toBe(false)
    bar()
    expect(screen.queryByTestId('gex-admin-buttons')).toBeNull()
  })

  it('a malformed token is not an administrator', () => {
    localStorage.setItem('gex_auth_session', JSON.stringify({ token: 'not.a.jwt' }))
    expect(isPlatformAdmin()).toBe(false)
  })
})

describe('Gabillon parameters', () => {
  const FUEL_CURVES = {
    applies: false, model: 'LBW',
    reason: 'The Gabillon two-factor model calibrates the CEPCI forward curve and nothing else, '
      + "so it is not the model for a renewable fuel's price curve. LBW is (rule 2).",
    why_nothing_is_shown: 'No LBW curve is shown in its place: LBW needs at least ten annual '
      + 'observations and this platform records no price history for any fuel.',
    action: 'Record a price series for the fuel.',
  }

  it("states that a fuel's curve is not Gabillon's, and still shows the CEPCI forward rows", async () => {
    answer({
      molecules: [], fuel_curves: FUEL_CURVES,
      cepci_forward: [{ ref_id: '317b8568-x', parameter_key: 'cepci_forward_2026', value_low: 749.2, value_base: 834.6,
        value_high: 925.8, state: 'approved', proposed_by: 'script', approved_by: 'jean-marie_greenearthx_com', approved_at: '2026-11-20T13:50' }],
      notes: ["Gabillon's one subject is the CEPCI forward curve (rule 1)."],
    })
    render(<MemoryRouter><GabillonParametersPage /></MemoryRouter>)
    await waitFor(() => expect(screen.getByTestId('gabillon-parameters')).toBeInTheDocument())
    const panel = screen.getByTestId('fuel-curves-not-gabillon')
    expect(panel).toHaveTextContent('calibrates the CEPCI forward curve and nothing else')
    expect(panel).toHaveTextContent('LBW is')
    // It must say why nothing is shown, or a reader takes the blank for a fault.
    expect(panel).toHaveTextContent('ten annual observations')
    expect(panel).toHaveTextContent('no price history for any fuel')
    expect(panel).toHaveTextContent('Record a price series')
    // Gabillon's actual subject is untouched.
    expect(within(screen.getByTestId('cepci-forward-rows')).getByText('834.6')).toBeInTheDocument()
    expect(screen.getByText(/one subject is the CEPCI forward/)).toBeInTheDocument()
  })

  it('renders no per-molecule parameter even when the payload carries some', async () => {
    // The table is GONE, not merely fed an empty list: a screen that still renders whatever
    // arrives would print a Gabillon curve per fuel again the moment anything sent one.
    answer({
      molecules: [{ key: 'E_METHANOL', label: 'e-Methanol', unit: '€/t', calibration_status: 'SEED',
        params: { alpha: 0.65, sigma_s: 0.3, mu_equilibrium_eur_t: 800, n_observations: 0 } }],
      fuel_curves: FUEL_CURVES, cepci_forward: [], notes: [],
    })
    render(<MemoryRouter><GabillonParametersPage /></MemoryRouter>)
    await waitFor(() => expect(screen.getByTestId('gabillon-parameters')).toBeInTheDocument())
    expect(screen.queryByText('0.65')).toBeNull()
    expect(screen.queryByText('e-Methanol')).toBeNull()
    expect(screen.queryByText('SEED', { selector: 'td' })).toBeNull()
    expect(screen.queryByText(/Parameters by molecule/)).toBeNull()
  })

  it('a refusal is shown as the server said it, never as an empty table', async () => {
    answer({ detail: { code: 'GEX_STAFF_ONLY', message: 'The GEX staff console is for GEX platform administrators.' } }, 403)
    render(<MemoryRouter><GabillonParametersPage /></MemoryRouter>)
    await waitFor(() => expect(screen.getByTestId('gabillon-error')).toHaveTextContent('GEX platform administrators'))
  })
})

describe('TEA parameters', () => {
  const body = {
    engine: {
      fingerprint: { openpytea_version: '3.2.3', correlations: 2, cepci_year_range: [1987, 2024], hash: 'sha256:abc' },
      renamed_categories: { 'Compressors & blowers': 'Compressors, fans, & blowers' },
      correlations: [
        { key: 'co2_compressor_manzolini_2011', category: 'Compressors, fans, & blowers', type: 'CO2 compressor', units: 'MWe', cost_year: '2011', source: 'Manzolini 2011' },
        { key: 'electrolyzer_nrel_2008', category: 'Electrolyzers & fuel cells', type: 'Electrolyzer (PEM / alkaline)', units: 'kW', cost_year: '2008', source: 'NREL 2008' },
      ],
      note: 'Pinned, not editable.',
    },
    equipment_spec: [{ spec_id: 's1', fuel_id: 'E_METHANOL', role: 'CO2 feed compressor', category: 'Compressors, fans, & blowers',
      equipment_type: 'CO2 compressor', material: 'Carbon steel', base_param: 6, base_param_unit: 'MWe', scale_exp: 0.65, state: 'approved',
      proposed_by: 'SEED_PROCESS_FUNCTIONS', approved_by: 'SEED_APPROVED_IN_FORCE' }],
    correlation_sets_seen: [{ set_hash: 'sha256:abc', openpytea_version: '3.2.3', correlations: 430, state: 'unreviewed' }],
    reference: [{ ref_id: 'r1', parameter_key: 'tea_fx_usd_to_eur', value_base: 0.9248, unit: 'EUR/USD', state: 'approved' }],
  }

  it('lists the pinned correlations, filters them, and names the retired categories', async () => {
    answer(body)
    render(<MemoryRouter><TeaParametersPage /></MemoryRouter>)
    await waitFor(() => expect(screen.getByTestId('tea-parameters')).toBeInTheDocument())
    expect(screen.getByTestId('correlations').querySelectorAll('tbody tr')).toHaveLength(2)
    fireEvent.change(screen.getByLabelText('Search correlations'), { target: { value: 'nrel' } })
    expect(screen.getByTestId('correlations').querySelectorAll('tbody tr')).toHaveLength(1)
    expect(screen.getByTestId('renamed-categories')).toHaveTextContent('Compressors & blowers')
    expect(within(screen.getByTestId('correlation-sets')).getByText(/\(running\)/)).toBeInTheDocument()
    expect(within(screen.getByTestId('equipment-spec')).getByText('SEED_PROCESS_FUNCTIONS / SEED_APPROVED_IN_FORCE')).toBeInTheDocument()
    expect(within(screen.getByTestId('tea-reference')).getByText('0.9248')).toBeInTheDocument()
  })
})
