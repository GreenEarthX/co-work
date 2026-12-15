/**
 * Money on screen, in the currency of the record it comes from (D1, JML 29 Nov 2026).
 *
 * Every API record that carries an amount now carries `currency` (backend guardrail
 * tests/test_currency_guardrails.py). Screens never write a currency themselves: they read it from the record
 * and pass it here. ISO codes, never symbols, so USD and EUR read the same way. The `_eur` field names in the
 * API are historical: the amount is in the record's `currency`.
 *
 * A record from before D1 states no currency; it was EUR, and `ccyOf` says so. That fallback lives here only.
 */
export type Currency = string

export const LEGACY_CURRENCY: Currency = 'EUR'

/** The currency of a record (or of the first record that states one). */
export function ccyOf(...records: Array<{ currency?: string | null } | null | undefined>): Currency {
  for (const r of records) if (r?.currency) return String(r.currency).toUpperCase()
  return LEGACY_CURRENCY
}

const n0 = (v: number, max: number, min = 0) =>
  v.toLocaleString('en-GB', { minimumFractionDigits: min, maximumFractionDigits: max })

/** "USD 21.8M"; a missing value is the dash (or `missing`), never 0. */
export function millions(v: number | null | undefined, ccy: Currency, digits = 1, missing = '—'): string {
  return v == null || !Number.isFinite(v) ? missing : `${ccy} ${n0(v / 1e6, digits)}M`
}

/** "USD 1.20/kg". */
export function perKg(v: number | null | undefined, ccy: Currency, digits = 2, missing = '—'): string {
  return v == null || !Number.isFinite(Number(v)) ? missing : `${ccy} ${Number(v).toFixed(digits)}/kg`
}

/** "USD 1,234" or "USD 1,234/t" with a unit. */
export function amount(v: number | null | undefined, ccy: Currency, unit = '', digits = 0, missing = '—'): string {
  return v == null || !Number.isFinite(Number(v)) ? missing : `${ccy} ${n0(Number(v), digits)}${unit ? `/${unit}` : ''}`
}

/** A column or field label: "USD/kg", "M USD", "USD". */
export const unitLabel = (ccy: Currency, per?: string) => (per ? `${ccy}/${per}` : ccy)
export const millionsLabel = (ccy: Currency) => `M ${ccy}`

/** Currencies a market price may be stated in (the backend takes any ISO code; these are the ones offered). */
export const MARKET_CURRENCIES: Currency[] = ['USD', 'EUR', 'INR']
