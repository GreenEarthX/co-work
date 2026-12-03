import { describe, expect, it } from 'vitest'
import { defaultBasisFor, feedLine, formatTime, forwardDefaultName, indexLabel, personLabel } from '../teaDisplay'

describe('teaDisplay: the screen\'s rules, same as the workbook\'s', () => {
  it('a forward year is the GEX index; a measured year keeps the CEPCI name', () => {
    expect(indexLabel('CEPCI 2026 (Gabillon forward, row 317b8568-9a55-4700-b850-dbbcd004d481)'))
      .toEqual({ text: 'GEX index 2026 (forward, Gabillon P-forward, approved)', rowId: '317b8568-9a55-4700-b850-dbbcd004d481' })
    expect(indexLabel('CEPCI 2024').text).toBe('CEPCI 2024')
    expect(forwardDefaultName('cepci_forward.2025')).toBe('GEX index forward 2025')
  })

  it('times: UTC stored, shown in the zone with abbreviation and offset, right across the DST switch', () => {
    expect(formatTime('2026-11-20T23:07:30+00:00', 'Europe/Berlin', true)).toBe('2026-11-21 00:07 CET (UTC+01:00) · 2026-11-20 23:07 UTC')
    expect(formatTime('2026-03-29T00:30:00+00:00', 'Europe/Berlin')).toBe('2026-03-29 01:30 CET (UTC+01:00)')
    expect(formatTime('2026-03-29T01:30:00+00:00', 'Europe/Berlin')).toBe('2026-03-29 03:30 CEST (UTC+02:00)')
    expect(formatTime('2026-11-20T23:07:30')).toBe('time not recorded')
  })

  it('people by name; never the id', () => {
    expect(personLabel({ u: { name: 'Lisa Friedrich', organisation: 'HamburgOne.com' } }, 'u')).toBe('Lisa Friedrich, HamburgOne.com')
    expect(personLabel({}, 'lisa_friedrich_hamburgone_com')).toBe('unknown user')
  })

  it("an organisation's notice travels with its name (alembic 131)", () => {
    const people = { b: { name: 'TEST Banker', organisation: 'Macquarie (illustrative demo account) — Sydney',
      organisation_notice: 'Illustrative — not affiliated with or endorsed by Macquarie' } }
    expect(personLabel(people, 'b')).toBe('TEST Banker, Macquarie (illustrative demo account) — Sydney '
      + '(Illustrative — not affiliated with or endorsed by Macquarie)')
  })

  it('feedstock wording: shortfall only between nothing and everything', () => {
    const base = { feedstock: 'co2', required_t_per_year: 61875 }
    expect(feedLine('co2', [{ ...base, on_site_t_per_year: 50000, purchased_t_per_year: 11875 }])).toMatch(/purchased 11,875 \(shortfall\)/)
    expect(feedLine('co2', [{ ...base, on_site_t_per_year: 0, purchased_t_per_year: 61875 }])).toMatch(/\(purchased in full\)/)
    expect(feedLine('co2', [{ ...base, on_site_t_per_year: 0, purchased_t_per_year: 61875 }])).not.toMatch(/shortfall/)
  })

  it('the working-capital note follows the stored version', () => {
    expect(defaultBasisFor('openpytea.working_capital_interest', 'x working capital (OpenPyTEA 3.1: …)', '3.2.3'))
      .toBe('x working capital (none by default from OpenPyTEA 3.1)')
    expect(defaultBasisFor('openpytea.working_capital_interest', 'x', '3.0.0')).toMatch(/3\.0 charged/)
    expect(defaultBasisFor('openpytea.working_capital_interest', 'x', null)).toMatch(/version not recorded/)
  })
})
