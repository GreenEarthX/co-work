/**
 * The live certification gate names a US credit (45V) for every fuel. Printed under an Indian or
 * EU project it reads as if that credit applied (India demo, E7, 27 Nov 2026): only a US project
 * shows the credit line.
 */
import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { LiveCertGatePanel } from '../CertReadiness'

const GATE = {
  project_id: 'p', claim_states_from_ledger: {},
  gate: {
    fuel_id: 'E_METHANOL', pathway_class: 'RFNBO', certification_scheme: 'RFNBO — RED III Art. 27',
    ghg_method: 'RED III Annex VI', us_credit: '45V clean-H2 PTC on the hydrogen',
    required_cert_claims: ['additionality_passed'], waived_cert_claims: [],
    missing_claims: ['additionality_passed'], gate_open: false,
  },
}

afterEach(() => vi.unstubAllGlobals())

describe('LiveCertGatePanel', () => {
  it('prints no US credit for a project outside the US', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(GATE), { status: 200 })))
    render(<LiveCertGatePanel projectId="p" molecule="e-Methanol" country="IN" />)
    expect(await screen.findByText('GATE CLOSED')).toBeTruthy()
    expect(screen.queryByText(/45V/)).toBeNull()
  })

  it('prints the US credit for a US project', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(GATE), { status: 200 })))
    render(<LiveCertGatePanel projectId="p" molecule="e-Methanol" country="US" />)
    expect(await screen.findByText(/45V clean-H2 PTC/)).toBeTruthy()
  })
})
