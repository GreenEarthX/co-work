// Screen: Commitment signing screen (/commitment-signing, /finance/commitment-signing)
/**
 * CommitmentSigning — Signing ceremony for binding commercial acts.
 * Used by Trader/Finance to sign commitments AFTER WAE approval quorum.
 * Shows payload hash, record hash, and initiator signature on completion.
 *
 * Backend: POST /api/v1/commitments/sign
 *
 * The signer is the signed-in account and its company (server-side, from the
 * token) — 2026-10-25. The form used to send a typed-in user and company
 * (prefilled with a sample "usr_bp_01" / "bp_global_energy" on a non-existent
 * "proj_breizh_saf" with an invented Air France trade), and the server signed
 * in that name. The project is the selected one; the payload starts empty.
 */
import { useState } from 'react'
import { formatTime } from './teaDisplay'
import { useSelectedProject } from '@/contexts/ProjectContext'
import { FileSignature, CheckCircle, AlertCircle, Lock } from 'lucide-react'
import { commitmentsAPI } from '@/api'
import { ApprovalBanner } from '@/components/ApprovalBanner'

const ACTION_TYPES = [
  'SAF_FORWARD_SALE',
  'PPA_EXECUTION',
  'FINANCING_DRAWDOWN',
  'INSURANCE_PLACEMENT',
  'EPC_MILESTONE_PAYMENT',
  'CERTIFICATE_APPLICATION',
  'COUNTERPARTY_NDA',
]

interface SignedResult {
  commitment_id: string
  action_type: string
  initiator_signature: string
  payload_hash: string
  record_hash: string
  status: string
  initiator_timestamp: string
}

export function CommitmentSigning() {
  const { selectedProjectId } = useSelectedProject()
  const [form, setForm] = useState({
    action_type: 'SAF_FORWARD_SALE',
    approval_request_id: '',
    payload: '{\n}',
  })
  const [payloadError, setPayloadError] = useState<string | null>(null)
  const [signing, setSigning] = useState(false)
  const [result, setResult] = useState<SignedResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [pending] = useState(null)

  const handleSign = async () => {
    setPayloadError(null)
    setError(null)

    let parsedPayload: Record<string, any>
    try {
      parsedPayload = JSON.parse(form.payload)
    } catch {
      setPayloadError('Invalid JSON payload')
      return
    }

    if (!selectedProjectId) {
      setError('Select a project first.')
      return
    }
    setSigning(true)
    try {
      const res = await commitmentsAPI.sign({
        action_type: form.action_type,
        project_id: selectedProjectId,
        payload: parsedPayload,
        approval_request_id: form.approval_request_id || undefined,
      })
      setResult(res)
    } catch (e: any) {
      setError(e.message || 'Signing failed')
    } finally {
      setSigning(false)
    }
  }

  return (
    <div className="mx-auto max-w-6xl space-y-2 px-2 py-2">
      <div className="mb-3">
        <h1 className="text-[15px] font-bold text-slate-900 flex items-center gap-2">
          <FileSignature size={22} className="text-indigo-600" />
          Commitment Signing
        </h1>
        <p className="text-sm text-slate-500 mt-1">
          Domain 6 — CSS. Create a non-repudiable signed commitment record.
          Must be called after WAE approval quorum is reached.
        </p>
      </div>

      <ApprovalBanner pending={pending} />

      {result ? (
        /* Success: show signed commitment */
        <div className="border border-green-200 bg-green-50 p-3 space-y-2">
          <div className="flex items-center gap-2 text-green-700 font-semibold">
            <CheckCircle size={20} />
            Commitment signed successfully
          </div>
          <div className="space-y-2 text-sm">
            {[
              { label: 'Commitment ID', value: result.commitment_id },
              { label: 'Action Type', value: result.action_type },
              { label: 'Status', value: result.status },
              { label: 'Signed at', value: formatTime(result.initiator_timestamp) },
            ].map(({ label, value }) => (
              <div key={label} className="flex gap-3">
                <span className="text-slate-500 w-36 shrink-0">{label}:</span>
                <span className="font-medium text-slate-900">{value}</span>
              </div>
            ))}
          </div>

          <div className="space-y-2">
            {[
              { label: 'Payload Hash (SHA-256)', value: result.payload_hash },
              { label: 'Record Hash (SHA-256)', value: result.record_hash },
              { label: 'Initiator Signature', value: result.initiator_signature },
            ].map(({ label, value }) => (
              <div key={label}>
                <div className="text-xs text-slate-500 mb-1">{label}</div>
                <div className="bg-white border border-slate-200 p-2 text-xs font-mono text-slate-700 break-all">
                  {value}
                </div>
              </div>
            ))}
          </div>

          <div className="flex items-center gap-2 text-xs text-slate-500 pt-2 border-t border-green-200">
            <Lock size={12} />
            Record is append-only and cannot be deleted.
            eIDAS 910/2014 — legal standing in EU (Tier 4: QTSP-backed RSA/Ed25519).
          </div>

          <button
            onClick={() => setResult(null)}
            className="text-sm text-indigo-600 hover:text-indigo-800 underline"
          >
            Sign another commitment
          </button>
        </div>
      ) : (
        /* Form */
        <div className="border p-3 bg-white space-y-2">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="text-xs text-slate-600 block mb-1">Action Type</label>
              <select
                className="w-full border border-slate-200 px-2 py-2 text-sm"
                value={form.action_type}
                onChange={(e) => setForm({ ...form, action_type: e.target.value })}
              >
                {ACTION_TYPES.map((at) => (
                  <option key={at} value={at}>{at.replace(/_/g, ' ')}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="text-xs text-slate-600 block mb-1">Project</label>
              <div className="w-full border border-slate-200 px-2 py-2 text-sm font-mono bg-slate-50">
                {selectedProjectId || 'Select a project first'}
              </div>
            </div>
            <p className="col-span-2 text-xs text-slate-500">
              You sign as yourself, for your company — the server takes both from your sign-in.
            </p>
          </div>
          <div>
            <label className="text-xs text-slate-600 block mb-1">
              WAE Approval Request ID <span className="text-slate-400">(optional)</span>
            </label>
            <input
              className="w-full border border-slate-200 px-2 py-2 text-sm font-mono"
              placeholder="req-xxxxxxxx-xxxx-xxxx-xxxx"
              value={form.approval_request_id}
              onChange={(e) => setForm({ ...form, approval_request_id: e.target.value })}
            />
          </div>
          <div>
            <label className="text-xs text-slate-600 block mb-1">Payload (JSON)</label>
            <textarea
              className={`w-full border p-3 text-sm font-mono resize-none h-32 ${
                payloadError ? 'border-red-400' : 'border-gray-200'
              }`}
              value={form.payload}
              onChange={(e) => setForm({ ...form, payload: e.target.value })}
              spellCheck={false}
            />
            {payloadError && (
              <p className="text-xs text-red-600 mt-1">{payloadError}</p>
            )}
          </div>

          {error && (
            <div className="flex items-center gap-2 text-sm text-red-700 bg-red-50 border border-red-200 p-3">
              <AlertCircle size={16} />
              {error}
            </div>
          )}

          <div className="flex items-start gap-3 bg-amber-50 border border-amber-200 p-3">
            <AlertCircle size={16} className="text-amber-600 shrink-0 mt-0.5" />
            <p className="text-xs text-amber-800">
              By signing this commitment, you confirm that WAE approval quorum has been met
              and the payload is accurate. This record cannot be deleted.
              Dev mode: HMAC-SHA256. Production: RSA-2048/Ed25519 via HSM/QTSP.
            </p>
          </div>

          <button
            onClick={handleSign}
            disabled={signing}
            className="w-full flex items-center justify-center gap-2 py-1.5 bg-indigo-600 text-white hover:bg-indigo-700 disabled:opacity-50 font-medium"
          >
            <Lock size={16} />
            {signing ? 'Signing…' : 'Sign Commitment'}
          </button>
        </div>
      )}

      <div className="mt-3 text-xs text-slate-400 border-t pt-4">
        Domain 6 — CSS · eIDAS Regulation 910/2014 ·
        Chain: ABAC → SoD → DRPL → WAE → [quorum] → CSS → DB
      </div>
    </div>
  )
}
