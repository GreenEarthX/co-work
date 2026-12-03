// Demo personas for the login page (P3.3, 25 Nov 2026).
//
// This module is imported ONLY through LoginPage's SHOW_DEMO_ACCOUNTS branch, so a production
// build that does not set VITE_SHOW_DEMO_ACCOUNTS=true contains none of it: no names, no
// password. Who each persona is and what it should see: docs/DEMO_ACCOUNTS.md.
// The accounts themselves live in the database (seeded by backend/app/core/auth.py
// DEMO_USER_SEEDS); hiding this list deletes nothing.
import type { UserRole } from '@/contexts/UserRoleContext';


export interface DemoUser {
  role: UserRole;
  title: string;       // job title for display
  group: DemoGroup;
}

export type DemoGroup = 'Producers' | 'Offtakers' | 'Bankers' | 'Engineers' | 'Insurers';

export const DEMO_USERS: Record<string, DemoUser> = {
  // ── PRODUCERS — HamburgOne.com ─────────────────────────────────────────────
  'lisa.friedrich@hamburgone.com': {
    title: 'CEO / CFO · HamburgOne.com',
    group: 'Producers',
    role: {
      company_type: 'PRODUCER',
      service_type: null,
      business_function: 'EXECUTIVE',
      company_name: 'HamburgOne.com',
      user_name: 'Lisa Friedrich',
    },
  },
  'mark.puntz@hamburgone.com': {
    title: 'Chief Engineer · HamburgOne.com',
    group: 'Producers',
    role: {
      company_type: 'PRODUCER',
      service_type: null,
      business_function: 'ENGINEERING',
      company_name: 'HamburgOne.com',
      user_name: 'Mark Puntz',
    },
  },
  'lucie.mertz@hamburgone.com': {
    title: 'CCO · HamburgOne.com',
    group: 'Producers',
    role: {
      company_type: 'PRODUCER',
      service_type: null,
      business_function: 'COMMERCIAL',
      company_name: 'HamburgOne.com',
      user_name: 'Lucie Mertz',
    },
  },
  // ── PRODUCERS — Madrid2.com ────────────────────────────────────────────────
  'diego.martinez@madrid2.com': {
    title: 'CEO · Madrid2.com',
    group: 'Producers',
    role: {
      company_type: 'PRODUCER',
      service_type: null,
      business_function: 'EXECUTIVE',
      company_name: 'Madrid2.com',
      user_name: 'Diego Martinez',
    },
  },
  'claudia.nunez@madrid2.com': {
    title: 'CCO · Madrid2.com',
    group: 'Producers',
    role: {
      company_type: 'PRODUCER',
      service_type: null,
      business_function: 'COMMERCIAL',
      company_name: 'Madrid2.com',
      user_name: 'Claudia Nunez',
    },
  },
  // ── PRODUCERS — ETFuels ─────────────────────────────────────────────────────
  'thierry.groell@etfuels.com': {
    title: 'SVP Trading & Capital Strategy · ETFuels',
    group: 'Producers',
    role: {
      company_type: 'PRODUCER',
      service_type: null,
      business_function: 'FINANCE_TREASURY',
      company_name: 'ETFuels SA',
      user_name: 'Thierry Groell',
      capabilities: ['PRODUCE', 'SELL', 'TRADE'],
    },
  },
  'felix.leworthy@etfuels.com': {
    title: 'Co-Founder & CCO · ETFuels',
    group: 'Producers',
    role: {
      company_type: 'PRODUCER',
      service_type: null,
      business_function: 'COMMERCIAL',
      company_name: 'ETFuels SA',
      user_name: 'Felix Leworthy',
      capabilities: ['PRODUCE', 'SELL', 'TRADE'],
    },
  },
  // ── OFFTAKERS ──────────────────────────────────────────────────────────────
  'karl.tish@brementhree.com': {
    title: 'CEO · BremenThree AG (Prosumer)',
    group: 'Offtakers',
    role: {
      company_type: 'OFFTAKER',
      service_type: null,
      business_function: 'EXECUTIVE',
      company_name: 'BremenThree AG',
      user_name: 'Karl Tish',
      capabilities: ['OFFTAKE', 'PRODUCE', 'SELL'],
      credit_rating: 'A-',
      credit_rating_source: 'S&P',
      export_licenses: ['DE'],
      token_ready: true,
      transformation_license: true,
    },
  },
  'frank.sabak@brementhree.com': {
    title: 'Purchasing · BremenThree AG (Prosumer)',
    group: 'Offtakers',
    role: {
      company_type: 'OFFTAKER',
      service_type: null,
      business_function: 'COMMERCIAL',
      company_name: 'BremenThree AG',
      user_name: 'Frank Sabak',
      capabilities: ['OFFTAKE', 'PRODUCE', 'SELL'],
      credit_rating: 'A-',
      credit_rating_source: 'S&P',
      export_licenses: ['DE'],
      token_ready: true,
      transformation_license: true,
    },
  },
  'luc.marchand@rotterdamofftake4.com': {
    title: 'CFO · RotterdamOfftake4 AG (End-buyer)',
    group: 'Offtakers',
    role: {
      company_type: 'OFFTAKER',
      service_type: null,
      business_function: 'FINANCE_TREASURY',
      company_name: 'RotterdamOfftake4 AG',
      user_name: 'Luc Marchand',
      capabilities: ['OFFTAKE'],
      credit_rating: 'BBB+',
      credit_rating_source: 'HOUSE_BANK',
      export_licenses: ['NL', 'DE', 'BE'],
      token_ready: true,
      aggregation_limit_mt: 10000,
    },
  },
  // ── BANKERS ────────────────────────────────────────────────────────────────
  'henrik.vost@nordlb.com': {
    title: 'Project Finance · NordLB',
    group: 'Bankers',
    role: {
      company_type: 'THIRD_PARTY',
      service_type: 'BANK',
      business_function: 'FINANCE_TREASURY',
      company_name: 'NordLB',
      user_name: 'Henrik Vost',
    },
  },
  'sander.devries@abnamro.com': {
    title: 'Structured Lending · ABN-AMRO',
    group: 'Bankers',
    role: {
      company_type: 'THIRD_PARTY',
      service_type: 'BANK',
      business_function: 'FINANCE_TREASURY',
      company_name: 'ABN-AMRO',
      user_name: 'Sander de Vries',
    },
  },
  // ── ENGINEERS ──────────────────────────────────────────────────────────────
  'olaf.jacques@siemens-energy.com': {
    title: 'Process Engineer · Siemens Energy',
    group: 'Engineers',
    role: {
      company_type: 'THIRD_PARTY',
      service_type: 'ENGINEER',
      business_function: 'ENGINEERING',
      company_name: 'Siemens Energy',
      user_name: 'Olaf Jacques',
    },
  },
  // ── INSURERS ───────────────────────────────────────────────────────────────
  'florian.schmidt@allianz.com': {
    title: 'Risk Engineer · Allianz',
    group: 'Insurers',
    role: {
      company_type: 'THIRD_PARTY',
      service_type: 'INSURER',
      business_function: 'FINANCE_TREASURY',
      company_name: 'Allianz',
      user_name: 'Florian Schmidt',
    },
  },
  'phillipe.blanker@zurich.com': {
    title: 'Underwriter · Zürich Versicherung AG',
    group: 'Insurers',
    role: {
      company_type: 'THIRD_PARTY',
      service_type: 'INSURER',
      business_function: 'FINANCE_TREASURY',
      company_name: 'Zürich Versicherung AG',
      user_name: 'Phillipe Blanker',
    },
  },
};

// The shared password is filled in a DEVELOPMENT build only. A hosted TEST copy (built with
// VITE_SHOW_DEMO_ACCOUNTS=true) fills the email alone: anything in the bundle is public, so
// there each demo account has its own password, typed from a password manager.
export const DEMO_PASSWORD: string = import.meta.env.DEV ? 'demo1234' : '';

// ─── Group metadata ───────────────────────────────────────────────────────────
export const GROUP_META: Record<DemoGroup, { label: string }> = {
  Producers: { label: 'Producers' },
  Offtakers: { label: 'Offtakers' },
  Bankers: { label: 'Banks' },
  Engineers: { label: 'Engineering' },
  Insurers: { label: 'Insurance' },
};

/** The demo sign-in list. `onPick` fills the form; it never signs in by itself. */
export default function DemoAccountsPanel({ onPick }: { onPick: (email: string, password: string) => void }) {
  return (
    <div className="mt-8 rounded-2xl border overflow-hidden" style={{ borderColor: 'var(--border)', background: 'var(--surface-muted)' }}>
      <div className="flex items-center justify-between px-4 py-3 border-b" style={{ borderColor: 'var(--border)' }}>
        <p className="text-xs font-bold uppercase tracking-[0.16em]" style={{ color: 'var(--text-secondary)' }}>Demo Accounts</p>
        {DEMO_PASSWORD
          ? <code className="text-xs" style={{ color: 'var(--text-muted)' }}>development build: password filled</code>
          : <span className="text-xs" style={{ color: 'var(--text-muted)' }}>fills the email; type the account's password</span>}
      </div>
      <div>
        {(Object.keys(GROUP_META) as DemoGroup[]).map((group) => {
          const { label } = GROUP_META[group];
          const members = Object.entries(DEMO_USERS).filter(([, u]) => u.group === group);
          return (
            <div key={group} className="px-4 py-3" style={{ borderTop: '1px solid var(--border)' }}>
              <p className="text-[11px] font-semibold mb-2 uppercase tracking-[0.14em]" style={{ color: 'var(--text-muted)' }}>
                {label}
              </p>
              <div className="space-y-1">
                {members.map(([emailAddr, user]) => (
                  <button
                    key={emailAddr}
                    type="button"
                    onClick={() => onPick(emailAddr, DEMO_PASSWORD)}
                    className="w-full flex items-center justify-between gap-3 px-3 py-2.5 rounded-xl text-left group transition-colors"
                    style={{ background: 'var(--surface)' }}
                  >
                    <div className="min-w-0">
                      <div className="text-xs font-semibold truncate" style={{ color: 'var(--text-primary)' }}>
                        {user.role.user_name}
                      </div>
                      <div className="text-xs truncate" style={{ color: 'var(--text-muted)' }}>{user.title}</div>
                    </div>
                    <span className="text-xs font-mono shrink-0 transition-colors" style={{ color: 'var(--brand)' }}>
                      fill →
                    </span>
                  </button>
                ))}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
