// Helper (no screen): a project's CAPEX and capacity as every screen shows them (JML, 24 Nov 2026).
/**
 * The server decides the figure and its source (backend core/project_figures.py, on /projects/visible):
 * the owner sees the latest live TEA run's fixed capital and its cost basis's nameplate; anyone else, the
 * project record's figure labelled "declared at onboarding, no source". A screen never picks between
 * them itself, and never shows the declared figure as the plant's when the chain has one.
 */
import type { CustomerProject } from '@/data/customerProjects'
import { ccyOf, millions } from '@/lib/money'

export interface FigureSource { value: number | null; kind: 'TEA_RUN' | 'COST_BASIS' | 'PUBLISHED_RETURNS' | 'PROJECT_RECORD'
  ref: string | null; label: string; t_per_year?: number; currency?: string }

// D1: in the currency of the figure's source (a TEA run, a published version, or the onboarding record).
const m = (n: number, ccy: string) => millions(n, ccy)
const n0 = (n: number) => n.toLocaleString('en-GB', { maximumFractionDigits: 0 })

export const capexText = (p: CustomerProject) =>
  (p.capex_eur == null ? 'not recorded' : m(p.capex_eur, ccyOf(p.capex_source as { currency?: string } | undefined)))

export function capacityText(p: CustomerProject): string {
  const t = p.capacity_source?.t_per_year
  if (t) return `${n0(t)} t/yr nameplate (${(t / 365).toFixed(1)} t/day)`
  return p.capacity_mtpd ? `${p.capacity_mtpd} t/day` : 'not recorded'
}

/** The onboarding figure still differs from the chain's: say so, once, with both numbers. */
export function declaredDiffers(p: CustomerProject): boolean {
  const d = p.declared
  if (!d) return false
  const capex = p.capex_source?.kind !== 'PROJECT_RECORD' && d.capex_eur != null && d.capex_eur !== p.capex_eur
  const cap = p.capacity_source?.kind !== 'PROJECT_RECORD' && !!d.capacity_mtpd && Math.abs(d.capacity_mtpd - p.capacity_mtpd) > 0.05
  return capex || cap
}

export function declaredLine(p: CustomerProject): string {
  const d = p.declared ?? {}
  const parts = []
  if (d.capex_eur != null && p.capex_source?.kind !== 'PROJECT_RECORD' && d.capex_eur !== p.capex_eur) parts.push(`CAPEX ${m(d.capex_eur, ccyOf(d as { currency?: string }))}`)
  if (d.capacity_mtpd && p.capacity_source?.kind !== 'PROJECT_RECORD' && Math.abs(d.capacity_mtpd - p.capacity_mtpd) > 0.05) parts.push(`${d.capacity_mtpd} t/day`)
  return `Declared at onboarding, no source, not used: ${parts.join(', ')}.`
}
