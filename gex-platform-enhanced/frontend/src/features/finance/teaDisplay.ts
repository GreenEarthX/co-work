// Helper (no screen): how a stored TEA run is SHOWN (JML's operating-costs review, 24 Nov 2026).
/**
 * The same rules as backend core/tea_display.py (the workbook), so screen, Print and Excel agree:
 *   · a forward index year is the GEX index, never "CEPCI" (measured years keep the CEPCI name);
 *   · people by name and organisation from their records, never by the email-derived user id;
 *   · times stored UTC, shown in the viewer's zone with abbreviation and offset (Print adds UTC);
 *   · a feedstock line states required, self-supplied and purchased tonnes, and the price's registry row;
 *   · version-dependent notes keyed to the run's STORED OpenPyTEA version.
 * Display only: nothing here changes a stored run. Findings: docs/reviews/TEA_opcost_review_findings.md.
 */

/* eslint-disable @typescript-eslint/no-explicit-any */
const UUID_RE = /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/i
const FORWARD_RE = /^CEPCI\s+(\d{4})\s*\(Gabillon forward(?:,\s*row\s+([0-9a-f-]+))?\)\s*$/i

export function indexLabel(basis: string | undefined): { text: string; rowId: string | null } {
  const s = String(basis ?? '').trim()
  const m = FORWARD_RE.exec(s)
  return m ? { text: `GEX index ${m[1]} (forward, Gabillon P-forward, approved)`, rowId: m[2] ?? null } : { text: s, rowId: null }
}

export const forwardDefaultName = (name: string) =>
  /^cepci_forward\.(\d{4})$/.test(name) ? `GEX index forward ${name.split('.')[1]}` : name
export const forwardBasisText = (basis: string) => String(basis ?? '').replace(/\bCEPCI\b/g, 'published cost index')

export const initials = (name?: string | null) =>
  String(name ?? '').split(/[\s-]+/).filter(Boolean).map(p => p[0].toUpperCase()).join('')

export function personLabel(people: Record<string, any> | undefined, userId?: string | null): string {
  if (!userId) return 'not recorded'
  const p = people?.[userId]
  if (!p?.name) return 'unknown user'
  const org = p.organisation ? `, ${p.organisation}` : ''
  // An organisation's notice (alembic 131) travels with its name, e.g. an illustrative demo account.
  const notice = p.organisation_notice ? ` (${p.organisation_notice})` : ''
  return `${p.name}${org}${notice}${p.is_test_firm ? ' (TEST firm: its reviews count only on TEST projects)' : ''}`
}

function parseUtc(iso?: string | null): Date | null {
  if (!iso || !/(Z|[+-]\d{2}:\d{2})$/.test(String(iso))) return null      // no offset: never guessed
  const d = new Date(String(iso).replace(' ', 'T'))                         // a database timestamp's space
  return Number.isNaN(d.getTime()) ? null : d
}

/** '2026-11-21 00:07 CET (UTC+01:00)'; with utc: '… · 2026-11-20 23:07 UTC'. */
export function formatTime(iso?: string | null, timeZone?: string, withUtc = false): string {
  const d = parseUtc(iso)
  if (!d) return 'time not recorded'
  const tz = timeZone ?? Intl.DateTimeFormat().resolvedOptions().timeZone
  const parts = (opts: Intl.DateTimeFormatOptions) =>
    Object.fromEntries(new Intl.DateTimeFormat('en-GB', { timeZone: tz, hourCycle: 'h23', ...opts })
      .formatToParts(d).map(p => [p.type, p.value]))
  const p = parts({ year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', timeZoneName: 'short' })
  const off = parts({ timeZoneName: 'longOffset' }).timeZoneName as string      // 'GMT+01:00' or 'GMT'
  const offset = off === 'GMT' ? 'UTC+00:00' : off.replace('GMT', 'UTC')
  const abbr = /^GMT[+-]/.test(p.timeZoneName) ? offset : p.timeZoneName
  const shown = `${p.year}-${p.month}-${p.day} ${p.hour}:${p.minute} ${abbr} (${offset})`
  if (!withUtc) return shown
  return `${shown} · ${d.toISOString().slice(0, 16).replace('T', ' ')} UTC`
}

export function priceSource(stored: string | undefined, refs: Record<string, any> = {}, people: Record<string, any> = {}): string {
  const s = String(stored ?? '')
  const m = UUID_RE.exec(s)
  const ref = m ? refs[m[0]] : null
  if (!ref) return s
  // initials when the approver is an account; else the record's own words (scripted approvals before 19 Nov 2026)
  const who = initials(people[ref.approved_by]?.name) || (ref.approved_by ? `"${ref.approved_by}"` : 'approver not recorded')
  const when = String(ref.approved_at ?? '').slice(0, 10) || 'date not recorded'
  const val = typeof ref.value_base === 'number' ? ` ${ref.value_base}${ref.unit ? ` ${ref.unit}` : ''}` : ''
  return `registry ${ref.parameter_key}${ref.region ? ` ${ref.region}` : ''}${val}, approved ${who} ${when} (${m![0].slice(0, 8)})`
}

const t = (n: number) => Math.round(n).toLocaleString('en-GB')

/** 'required 61,875 t/yr · self-supplied 50,000 · purchased 11,875 (shortfall) · price: …'. */
export function feedLine(stream: string, balance: any[] = [], stored?: string, refs: Record<string, any> = {},
                         people: Record<string, any> = {}): string {
  const row = balance.find(b => b.feedstock === stream)
  const price = priceSource(stored, refs, people)
  if (!row) return price || String(stored ?? '')
  const req = row.required_t_per_year ?? 0, own = row.on_site_t_per_year ?? 0
  const bought = row.purchased_t_per_year ?? Math.max(req - own, 0)
  const how = own <= 0 ? 'purchased in full' : own < req ? 'shortfall' : 'self-supplied in full'
  return [`required ${t(req)} t/yr`, `self-supplied ${t(Math.min(own, req))}`, `purchased ${t(bought)} (${how})`,
    ...(price ? [`price: ${price}`] : [])].join(' · ')
}

const ver = (v?: string | null) => String(v ?? '').split('.').slice(0, 3).map(Number)
export const versionLabel = (v?: string | null) => (v ? `OpenPyTEA ${v}` : 'OpenPyTEA version not recorded')

export function wcInterestNote(engineVersion?: string | null): string {
  if (!engineVersion) return 'version not recorded'
  const [a, b] = ver(engineVersion)
  return a > 3 || (a === 3 && b >= 1) ? 'none by default from OpenPyTEA 3.1' : 'OpenPyTEA 3.0 charged the discount rate'
}

export function defaultBasisFor(name: string, basis: string, engineVersion?: string | null): string {
  return name.endsWith('working_capital_interest') ? `x working capital (${wcInterestNote(engineVersion)})` : basis
}
