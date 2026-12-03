/**
 * The Project Profile writes nothing (JML, 25 Nov 2026). It used to show "saved" on a button (and
 * Cmd/Ctrl+S) that sent no request, so edits to CAPEX or capacity vanished on reload. Now an edit is a
 * labelled draft, no control or shortcut claims a save, and no request leaves the page for it.
 */
import { fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { ProjectProfilePage } from '../ProjectProfilePage'
import { CUSTOMER_PROJECTS } from '@/test/fixtures/customerProjects'

const HAMBURG = CUSTOMER_PROJECTS.find(p => p.id === 'proj_hamburgone_emethanol')!

vi.mock('@/hooks/useVisibleProjects', () => ({
  useVisibleProjects: () => ({ projects: [HAMBURG], isLoading: false, isError: false, isStaticFallback: false, isFetching: false }),
}))
vi.mock('@/contexts/UserRoleContext', () => ({
  useUserRole: () => ({
    role: { company_type: 'PRODUCER', service_type: null, business_function: 'EXECUTIVE',
      company_name: 'HamburgOne.com', user_name: 'Lisa Friedrich' },
    authSession: { token: 't' },
  }),
}))
vi.mock('@/hooks/useRiskFlags', () => ({ useRiskFlags: () => ({ flags: [] }) }))

afterEach(() => vi.unstubAllGlobals())

function renderProfile() {
  const fetchSpy = vi.fn(async () => new Response('null', { status: 404 }))
  vi.stubGlobal('fetch', fetchSpy)
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[`/projects/${HAMBURG.id}`]}>
        <Routes><Route path="/projects/:id" element={<ProjectProfilePage />} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return fetchSpy
}

function editCapex(value: string) {
  const row = screen.getByText('CAPEX', { selector: 'span' }).parentElement as HTMLElement
  fireEvent.click(within(row).getByTitle(/click to edit/i))
  const input = within(row).getByLabelText('CAPEX')
  fireEvent.change(input, { target: { value } })
  fireEvent.keyDown(input, { key: 'Enter' })
}

describe('Project Profile: no save that writes nothing', () => {
  it('has no save control and never says "saved"', () => {
    renderProfile()
    expect(screen.queryByRole('button', { name: /^save$/i })).toBeNull()
    editCapex('123456789')
    expect(screen.getByTestId('profile-draft-note').textContent).toMatch(/not saved/)
    expect(screen.queryByText(/^saved$/i)).toBeNull()
  })

  it('Cmd/Ctrl+S neither claims a save nor sends a request', () => {
    const fetchSpy = renderProfile()
    editCapex('123456789')
    const before = fetchSpy.mock.calls.length
    const ev = new KeyboardEvent('keydown', { key: 's', metaKey: true, cancelable: true })
    window.dispatchEvent(ev)
    fireEvent.keyDown(window, { key: 's', ctrlKey: true })
    expect(ev.defaultPrevented).toBe(false)          // the browser's own Save is not hijacked
    expect(fetchSpy.mock.calls.length).toBe(before)
    expect(screen.queryByText(/^saved$/i)).toBeNull()
    expect(screen.getByTestId('profile-draft-note')).toBeTruthy()
  })

  it('discarding the draft clears the note', () => {
    renderProfile()
    editCapex('123456789')
    fireEvent.click(screen.getByRole('button', { name: /discard draft/i }))
    expect(screen.queryByTestId('profile-draft-note')).toBeNull()
  })
})
