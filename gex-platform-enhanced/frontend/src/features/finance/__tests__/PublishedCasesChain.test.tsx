// Returns are published from the calculation chain only (JML, 24 Nov 2026).
import { render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { PublishedCases } from '../PublishedCases'

const ident = (id: string, name: string, chain: boolean) => ({
  version_id: id, case_id: name, case_name: name, version_number: 1, scenario: 'BASE', valuation_boundary: 'FULL_PROJECT',
  model_version: 'm', rules_version: '4.9.0', evidence_fingerprint: null, tea_case: null, published_at: '2026-11-18T12:14:07+00:00',
  content_sha256: "x", supersedes_version_id: null, input_versions: chain ? { chain: { source_versions: {} } } : null, chain_traced: chain,
  review: { needs_review: false, changes: [] }, withdrawal: null })

function mount(isOwnerFinance: boolean) {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => new Response(JSON.stringify(
    String(url).endsWith('/shares') ? { shares: [] }
      : String(url).endsWith('/audience-templates') ? { status: 'SUGGESTIONS', templates: {} }
      : { project_id: 'P', disclosure: 'OWNER', versions: [ident('a', 'Base case (chain)', true), ident('b', 'Typed case', false)] }),
    { status: 200 })))
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter>
    <PublishedCases projectId="P" isOwnerFinance={isOwnerFinance} /></MemoryRouter></QueryClientProvider>)
}

afterEach(() => vi.unstubAllGlobals())

describe('published returns cases: the chain is the only way in', () => {
  it('offers no publish button; the owner is sent to the Calculation Chain', async () => {
    mount(true)
    await waitFor(() => expect(screen.getByText(/traced to a saved chain/)).toBeInTheDocument())
    expect(screen.queryByRole('button', { name: /Publish/i })).toBeNull()
    expect(screen.getByTestId('publish-from-chain')).toHaveTextContent('Calculation Chain')
  })

  it('labels every version by where it came from, once', async () => {
    mount(false)
    await waitFor(() => expect(screen.getByText(/traced to a saved chain/)).toBeInTheDocument())
    expect(screen.getAllByText(/inputs typed, not traced/)).toHaveLength(1)
    expect(screen.queryByText(/FROM THE CHAIN/)).toBeNull()                       // one label, not two
    expect(screen.queryByTestId('publish-from-chain')).toBeNull()
  })
})

import { renderHook } from '@testing-library/react'
import { useChainReturnsVersion } from '../DevexBrief'

describe('the DEVEX brief shows only a live version published from the chain', () => {
  function hook(versions: any[]) {   // eslint-disable-line @typescript-eslint/no-explicit-any
    vi.stubGlobal('fetch', vi.fn(async (url: string) => new Response(JSON.stringify(
      String(url).includes('/versions/') ? { results: { fci_eur: 270e6 } } : { versions }), { status: 200 })))
    const qc = new QueryClient()
    return renderHook(() => useChainReturnsVersion('P'), {
      wrapper: ({ children }) => <QueryClientProvider client={qc}>{children}</QueryClientProvider> })
  }

  it('picks the latest chain-traced version that is not withdrawn', async () => {
    const { result } = hook([
      { ...ident('a', 'Chain v1', true), version_number: 1 },
      { ...ident('b', 'Typed', false) },
      { ...ident('c', 'Chain withdrawn', true), withdrawal: { reason: 'x' } }])
    await waitFor(() => expect(result.current.version).toBeTruthy())
    expect(result.current.latest?.version_id).toBe('a')
  })

  it('a typed or withdrawn version is never shown as the project return', async () => {
    const { result } = hook([ident('b', 'Typed', false), { ...ident('c', 'Chain', true), withdrawal: { reason: 'x' } }])
    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(result.current.latest).toBeNull()
  })
})

describe('people and times through the one formatter (P3.1, 25 Nov 2026)', () => {
  it('names the publisher and the share holder, never their ids, and states the time zone', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url: string) => new Response(JSON.stringify(
      String(url).endsWith('/shares') ? { shares: [{ entitlement_id: 'e', user_id: 'u_bank', version_id: 'a', case_id: null,
        granted_by: 'u_cfo', granted_at: '2026-11-20T10:00:00+00:00', expires_at: null, revoked_at: null, status: 'active' }],
        people: { u_bank: { name: 'Henrik Vost', organisation: 'NordLB' } } }
        : String(url).endsWith('/audience-templates') ? { status: 'SUGGESTIONS', templates: {} }
        : { project_id: 'P', disclosure: 'OWNER', versions: [{ ...ident('a', 'Base case (chain)', true), published_by: 'u_cfo' }],
            people: { u_cfo: { name: 'Lisa Friedrich', organisation: 'HamburgOne.com' } } }),
      { status: 200 })))
    render(<QueryClientProvider client={new QueryClient()}><MemoryRouter>
      <PublishedCases projectId="P" isOwnerFinance={true} /></MemoryRouter></QueryClientProvider>)
    await waitFor(() => expect(screen.getByText(/by Lisa Friedrich, HamburgOne.com/)).toBeInTheDocument())
    expect(screen.getByText(/UTC\+0[01]:00|UTC\+00:00/)).toBeInTheDocument()
    await waitFor(() => expect(screen.getByText('Henrik Vost, NordLB')).toBeInTheDocument())
    expect(screen.queryByText('u_bank')).toBeNull()
  })
})
