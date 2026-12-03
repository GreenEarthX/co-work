// Screen: Login screen (/login)
import React, { Suspense, lazy, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Eye, EyeOff, ArrowRight, ChevronRight } from 'lucide-react';
import { useUserRole } from '@/contexts/UserRoleContext';
import type { UserRole } from '@/contexts/UserRoleContext';

const AUTH_API_BASE_URL = '/api/v1';

// P3.3 (25 Nov 2026): the demo list shows in a development build (localhost) and nowhere else,
// unless a hosted TEST copy is built with VITE_SHOW_DEMO_ACCOUNTS=true. Written inline so the
// production build folds it to `false` and drops DemoAccountsPanel (names and password) entirely.
// The accounts stay in the database; see docs/DEMO_ACCOUNTS.md.
export const SHOW_DEMO_ACCOUNTS =
  import.meta.env.DEV || import.meta.env.VITE_SHOW_DEMO_ACCOUNTS === 'true';
const DemoAccountsPanel = SHOW_DEMO_ACCOUNTS ? lazy(() => import('./DemoAccountsPanel')) : null;

// One list renders both the sentence and the count, so they cannot disagree
// (the page once said "4 Fuel Molecules" beside a sentence naming five).
export const FUEL_MOLECULES = ['H₂', 'NH₃', 'e-NG', 'HVO', 'e-MeOH'] as const;


interface LoginResponse {
  access_token: string;
  refresh_token?: string;
  expires_at?: string;
  email: string;
  role: UserRole;
}

/** The server's refusal as one line of text. `detail` is a string for a wrong
 *  password, and an object ({error, account_state, reason}) for a correct
 *  password on an account that is not ACTIVE yet (403). Rendering that object
 *  as a React child threw and left a blank page (2026-11-03, first PENDING
 *  client account to sign in). */
export function loginErrorText(payload: unknown): string | null {
  const detail = (payload as { detail?: unknown } | null)?.detail;
  if (typeof detail === 'string' && detail) return detail;
  if (detail && typeof detail === 'object') {
    const { reason, error } = detail as { reason?: unknown; error?: unknown };
    if (typeof reason === 'string' && reason) return reason;
    if (typeof error === 'string' && error) return error;
  }
  return null;
}

// ─── Component ───────────────────────────────────────────────────────────────

export function LoginPage() {
  const { login, continueAsGuest } = useUserRole();
  const navigate = useNavigate();

  const [email, setEmail]       = useState('');
  const [password, setPassword] = useState('');
  const [showPwd, setShowPwd]   = useState(false);
  const [error, setError]       = useState('');
  const [loading, setLoading]   = useState(false);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setLoading(true);

    const normalizedEmail = email.trim().toLowerCase();

    try {
      const response = await fetch(`${AUTH_API_BASE_URL}/auth/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: normalizedEmail, password }),
      });

      const payload = await response.json().catch(() => null) as LoginResponse | { detail?: unknown } | null;

      if (!response.ok || !payload || !('access_token' in payload)) {
        setError(
          loginErrorText(payload)
            ?? 'Invalid credentials.',
        );
        return;
      }

      login({
        token: payload.access_token,
        refreshToken: payload.refresh_token ?? '',
        expiresAt: payload.expires_at ?? '',
        email: payload.email,
      }, payload.role);
      navigate('/projects');
    } catch {
      setError('Authentication service unavailable. Check the backend on port 8000.');
    } finally {
      setLoading(false);
    }
  };

  const handleGuest = () => {
    continueAsGuest();
    navigate('/');
  };

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[1.05fr_0.95fr]" style={{ background: 'var(--bg)' }}>
      {/* ── Left panel — branding ───────────────────────────────── */}
      <div
        className="hidden lg:flex flex-col justify-between p-14 border-r"
        style={{ background: 'var(--surface-muted)', borderColor: 'var(--border)' }}
      >
        {/* Logo */}
        <div className="flex items-center gap-3">
          <img
            src="/GreenEarthX-updated.png"
            alt="GreenEarthX"
            className="h-12 w-auto object-contain"
          />
        </div>

        {/* Headline */}
        <div className="max-w-xl">
          <div
            className="inline-flex items-center gap-2 rounded-full border px-4 py-2 text-[11px] font-semibold uppercase tracking-[0.16em] mb-8"
            style={{ background: 'var(--surface)', borderColor: 'var(--border)', color: 'var(--text-secondary)' }}
          >
            Decision Infrastructure for Green Fuels
          </div>
          <h1 className="text-[3.2rem] font-semibold leading-[1.05] mb-6" style={{ color: 'var(--text-primary)' }}>
            The operating system
            <br />
            for green fuel finance.
          </h1>
          <p className="text-[1.05rem] leading-8 max-w-lg" style={{ color: 'var(--text-secondary)' }}>
            Bankability assessment, capital structuring, and compliance
            for {FUEL_MOLECULES.slice(0, -1).join(', ')} and {FUEL_MOLECULES[FUEL_MOLECULES.length - 1]} projects — from speculative to
            financial close.
          </p>

          {/* Stats row */}
          <div className="grid grid-cols-3 gap-4 mt-14">
            {[
              { value: '12', label: 'Bankability Gates' },
              { value: '9', label: 'Lifecycle States' },
              { value: String(FUEL_MOLECULES.length), label: 'Fuel Molecules' },
            ].map(({ value, label }) => (
              <div
                key={label}
                className="rounded-2xl border p-5"
                style={{ background: 'var(--surface)', borderColor: 'var(--border)' }}
              >
                <div className="text-3xl font-semibold" style={{ color: 'var(--text-primary)' }}>{value}</div>
                <div className="text-[11px] mt-2 uppercase tracking-[0.14em]" style={{ color: 'var(--text-muted)' }}>
                  {label}
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Footer */}
        <p className="text-xs" style={{ color: 'var(--text-muted)' }}>
          © {new Date().getFullYear()} GreenEarthX · Proprietary
        </p>
      </div>

      {/* ── Right panel — login form ─────────────────────────────── */}
      <div className="flex items-center justify-center px-6 py-10 lg:px-10">
        <div
          className="w-full max-w-md rounded-[28px] border p-7 sm:p-9"
          style={{
            background: 'var(--surface)',
            borderColor: 'var(--border)',
            boxShadow: '0 18px 40px rgba(22, 33, 29, 0.06)',
          }}
        >
          {/* GEX logo */}
          <div className="flex items-center justify-start mb-10">
            <img
              src="/GreenEarthX-updated.png"
              alt="GreenEarthX"
              className="h-12 w-auto object-contain"
            />
          </div>

          <h2 className="text-3xl font-semibold mb-2" style={{ color: 'var(--text-primary)' }}>Welcome back</h2>
          <p className="text-sm mb-8" style={{ color: 'var(--text-secondary)' }}>
            Sign in to your GEX platform account.
          </p>

          <form onSubmit={handleLogin} className="space-y-5">
            {/* Email */}
            <div>
              <label className="block text-xs font-medium mb-1.5 uppercase tracking-[0.14em]" style={{ color: 'var(--text-muted)' }}>
                Email address
              </label>
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@company.com"
                required
                className="w-full border rounded-xl px-4 py-3
                           text-sm placeholder-gray-400
                           focus:outline-none focus:ring-4
                           transition-colors"
                style={{
                  background: 'var(--surface-muted)',
                  borderColor: 'var(--border)',
                  color: 'var(--text-primary)',
                }}
              />
            </div>

            {/* Password */}
            <div>
              <label className="block text-xs font-medium mb-1.5 uppercase tracking-[0.14em]" style={{ color: 'var(--text-muted)' }}>
                Password
              </label>
              <div className="relative">
                <input
                  type={showPwd ? 'text' : 'password'}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  required
                  className="w-full border rounded-xl px-4 py-3 pr-10
                             text-sm placeholder-gray-400
                             focus:outline-none focus:ring-4
                             transition-colors"
                  style={{
                    background: 'var(--surface-muted)',
                    borderColor: 'var(--border)',
                    color: 'var(--text-primary)',
                  }}
                />
                <button
                  type="button"
                  onClick={() => setShowPwd((v) => !v)}
                  className="absolute right-3 top-1/2 -translate-y-1/2 transition-colors"
                  style={{ color: 'var(--text-muted)' }}
                >
                  {showPwd ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </div>

            {/* Error */}
            {error && (
              <p className="text-xs rounded-xl px-3 py-2.5" style={{ color: '#9c3c32', background: '#f6e9e6', border: '1px solid #e6c8c2' }}>
                {error}
              </p>
            )}

            {/* Submit */}
            <button
              type="submit"
              disabled={loading}
              className="w-full flex items-center justify-center gap-2
                         text-white font-medium text-sm rounded-xl py-3
                         transition-colors"
              style={{ background: '#16211d' }}
            >
              {loading ? (
                <span className="w-4 h-4 border-2 border-white/30 border-t-white rounded-full animate-spin" />
              ) : (
                <>Sign in <ArrowRight className="w-4 h-4" /></>
              )}
            </button>
          </form>

          {/* Divider */}
          <div className="flex items-center gap-3 my-6">
            <div className="flex-1 h-px" style={{ background: 'var(--border)' }} />
            <span className="text-xs" style={{ color: 'var(--text-muted)' }}>or</span>
            <div className="flex-1 h-px" style={{ background: 'var(--border)' }} />
          </div>

          {/* Guest access */}
          <button
            onClick={handleGuest}
            className="w-full flex items-center justify-center gap-2
                       border text-sm font-medium
                       rounded-xl py-3 transition-colors"
            style={{ borderColor: 'var(--border)', color: 'var(--text-secondary)' }}
          >
            Explore as Guest
            <ChevronRight className="w-4 h-4" />
          </button>
          <p className="text-center text-xs mt-3" style={{ color: 'var(--text-muted)' }}>
            Guest access shows public content only. No project data or scores visible.
          </p>

          {DemoAccountsPanel && (
            <Suspense fallback={null}>
              <DemoAccountsPanel onPick={(addr, pwd) => { setEmail(addr); setPassword(pwd); }} />
            </Suspense>
          )}

        </div>
      </div>
    </div>
  );
}

export default LoginPage;
