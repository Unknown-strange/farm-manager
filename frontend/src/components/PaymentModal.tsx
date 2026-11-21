import { useState, useEffect } from 'react'
import { X, CheckCircle2, Coins, RotateCcw, History, AlertCircle } from 'lucide-react'
import { formatMoney } from '@/lib/money'
import { formatDate } from '@/lib/dates'
import type { DebtPayment, PaymentPayload } from '@/api/events'

export interface PaymentModalTarget {
  id: number
  kind: 'sale' | 'expense'
  title: string
  subtitle?: string
  totalAmount: number
  amountPaid: number
  paid: boolean
  payments?: DebtPayment[]
}

interface PaymentModalProps {
  target: PaymentModalTarget | null
  onClose: () => void
  onSubmitPayment: (id: number, kind: 'sale' | 'expense', payload: PaymentPayload) => void
  onMarkUnpaid?: (id: number, kind: 'sale' | 'expense') => void
  isLoading?: boolean
}

export function PaymentModal({
  target,
  onClose,
  onSubmitPayment,
  onMarkUnpaid,
  isLoading = false,
}: PaymentModalProps) {
  const [mode, setMode] = useState<'pay_bits' | 'adjust'>('pay_bits')
  const [amountInput, setAmountInput] = useState<string>('')
  const [setPaidInput, setSetPaidInput] = useState<string>('')
  const [noteInput, setNoteInput] = useState<string>('')
  const [reapplyToMoney, setReapplyToMoney] = useState<boolean>(false)
  const [errorMsg, setErrorMsg] = useState<string>('')

  useEffect(() => {
    if (!target) return
    const total = Number(target.totalAmount || 0)
    const paidSoFar = Number(target.amountPaid || 0)
    const remaining = Math.max(0, Number((total - paidSoFar).toFixed(2)))
    setErrorMsg('')
    setNoteInput('')
    setReapplyToMoney(false)
    setSetPaidInput(paidSoFar.toFixed(2))
    if (remaining > 0) {
      setMode('pay_bits')
      setAmountInput(remaining.toFixed(2))
    } else {
      setMode('adjust')
      setAmountInput(total.toFixed(2))
    }
  }, [target])

  if (!target) return null

  const total = Number(target.totalAmount || 0)
  const paidSoFar = Number(target.amountPaid || 0)
  const remaining = Math.max(0, Number((total - paidSoFar).toFixed(2)))
  const progressPct = total > 0 ? Math.min(100, Math.round((paidSoFar / total) * 100)) : 0
  const isExpense = target.kind === 'expense'

  const handlePayInBits = (e: React.FormEvent) => {
    e.preventDefault()
    setErrorMsg('')
    const val = parseFloat(amountInput)
    if (isNaN(val) || val <= 0) {
      setErrorMsg('Please enter an amount greater than 0')
      return
    }
    if (remaining > 0 && val > remaining + 0.001) {
      setErrorMsg(`Amount cannot exceed the remaining balance of ${formatMoney(remaining)}`)
      return
    }
    onSubmitPayment(target.id, target.kind, {
      amount: Number(val.toFixed(2)),
      note: noteInput.trim() || undefined,
      reapply_to_money: reapplyToMoney,
    })
  }

  const handleAdjustSave = (e: React.FormEvent) => {
    e.preventDefault()
    setErrorMsg('')
    const val = parseFloat(setPaidInput)
    if (isNaN(val) || val < 0) {
      setErrorMsg('Please enter a valid paid amount (0 or more)')
      return
    }
    if (val > total + 0.001) {
      setErrorMsg(`Paid amount cannot exceed total ${formatMoney(total)}`)
      return
    }
    onSubmitPayment(target.id, target.kind, {
      set_paid_amount: Number(val.toFixed(2)),
      note: noteInput.trim() || 'Adjusted paid balance',
      reapply_to_money: reapplyToMoney,
    })
  }

  const handleForceReapply = () => {
    onSubmitPayment(target.id, target.kind, {
      amount: paidSoFar > 0 ? paidSoFar : total,
      note: 'Re-applied cash impact to Money We Have',
      reapply_to_money: true,
    })
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 animate-in fade-in duration-150">
      <div className="bg-card border border-border rounded-xl shadow-modal w-full max-w-lg overflow-hidden">
        {/* Header */}
        <div className="px-5 py-4 border-b border-border flex items-center justify-between bg-canvas/50">
          <div>
            <span
              className={`inline-flex items-center px-2 py-0.5 rounded text-[11px] font-semibold mb-1 ${
                isExpense
                  ? 'bg-danger-bg text-danger border border-danger-border'
                  : 'bg-success-bg text-success border border-success-border'
              }`}
            >
              {isExpense ? 'Borrowed Expense (Subtracts from Money)' : 'Borrowed Sale (Adds to Money)'}
            </span>
            <h3 className="text-title-section text-ink">{target.title}</h3>
            {target.subtitle && <p className="text-xs text-muted">{target.subtitle}</p>}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-muted hover:text-ink hover:bg-canvas transition-colors"
          >
            <X size={18} />
          </button>
        </div>

        <div className="p-5 space-y-5 max-h-[82vh] overflow-y-auto">
          {/* Balance Summary Strip */}
          <div className="p-4 rounded-lg bg-canvas border border-border space-y-3">
            <div className="grid grid-cols-3 gap-2 text-center">
              <div className="p-2 rounded bg-card border border-border/70">
                <span className="block text-[11px] text-muted uppercase font-semibold">Total Owed</span>
                <span className="text-sm font-bold text-ink tabular-nums">{formatMoney(total)}</span>
              </div>
              <div className="p-2 rounded bg-card border border-border/70">
                <span className="block text-[11px] text-muted uppercase font-semibold">Paid So Far</span>
                <span className="text-sm font-bold text-success tabular-nums">
                  {formatMoney(paidSoFar)}
                </span>
              </div>
              <div className="p-2 rounded bg-card border border-border/70">
                <span className="block text-[11px] text-muted uppercase font-semibold">Remaining</span>
                <span className="text-sm font-bold text-warn tabular-nums">
                  {formatMoney(remaining)}
                </span>
              </div>
            </div>

            {/* Progress bar */}
            <div className="space-y-1">
              <div className="flex justify-between text-xs text-muted">
                <span>Payment Progress</span>
                <span className="font-semibold text-ink">{progressPct}% paid</span>
              </div>
              <div className="w-full h-2 bg-border rounded-full overflow-hidden">
                <div
                  className={`h-full transition-all ${
                    progressPct >= 100 ? 'bg-success' : progressPct > 0 ? 'bg-warn' : 'bg-muted'
                  }`}
                  style={{ width: `${progressPct}%` }}
                />
              </div>
            </div>
          </div>

          {/* Mode Tabs */}
          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => {
                setMode('pay_bits')
                setErrorMsg('')
              }}
              className={`py-2 px-3 rounded-lg text-xs font-semibold border transition-colors flex items-center justify-center gap-1.5 ${
                mode === 'pay_bits'
                  ? 'bg-brand text-white border-brand'
                  : 'bg-canvas text-muted border-border hover:text-ink'
              }`}
            >
              <Coins size={14} />
              Pay in Bits / Full
            </button>
            <button
              type="button"
              onClick={() => {
                setMode('adjust')
                setErrorMsg('')
              }}
              className={`py-2 px-3 rounded-lg text-xs font-semibold border transition-colors flex items-center justify-center gap-1.5 ${
                mode === 'adjust'
                  ? 'bg-brand text-white border-brand'
                  : 'bg-canvas text-muted border-border hover:text-ink'
              }`}
            >
              <RotateCcw size={14} />
              Adjust / Fix Existing
            </button>
          </div>

          {errorMsg && (
            <div className="p-3 rounded-lg bg-danger-bg border border-danger-border text-danger text-xs font-medium flex items-center gap-2">
              <AlertCircle size={15} className="flex-shrink-0" />
              <span>{errorMsg}</span>
            </div>
          )}

          {mode === 'pay_bits' ? (
            <form onSubmit={handlePayInBits} className="space-y-4">
              {remaining <= 0 ? (
                <div className="p-3.5 rounded-lg bg-success-bg/50 border border-success-border text-xs text-ink space-y-2">
                  <p className="font-semibold text-success flex items-center gap-1.5">
                    <CheckCircle2 size={15} />
                    This record is currently marked as Fully Paid ({formatMoney(total)}).
                  </p>
                  <p className="text-muted">
                    Need to change it to partially paid, or did an earlier payment not {isExpense ? 'subtract from' : 'add to'} your Money We Have? Switch to the <strong>Adjust / Fix Existing</strong> tab above.
                  </p>
                </div>
              ) : (
                <>
                  <div>
                    <label className="block text-xs font-semibold text-ink mb-1.5">
                      Amount Being Paid Now (GH₵)
                    </label>
                    <input
                      type="number"
                      step="0.01"
                      min="0.01"
                      max={remaining}
                      value={amountInput}
                      onChange={(e) => setAmountInput(e.target.value)}
                      className="input-field w-full text-base font-bold tabular-nums"
                      placeholder={`Up to ${remaining.toFixed(2)}`}
                      required
                    />
                    {/* Quick Amount Pills */}
                    <div className="flex flex-wrap items-center gap-1.5 mt-2">
                      <span className="text-[11px] text-muted mr-1">Quick select:</span>
                      {[
                        { label: '25%', val: Number((remaining * 0.25).toFixed(2)) },
                        { label: '50%', val: Number((remaining * 0.5).toFixed(2)) },
                        { label: `Full Remaining (${formatMoney(remaining)})`, val: remaining },
                      ]
                        .filter((p) => p.val > 0)
                        .map((pill) => (
                          <button
                            key={pill.label}
                            type="button"
                            onClick={() => setAmountInput(pill.val.toFixed(2))}
                            className="px-2.5 py-1 rounded-full text-[11px] font-semibold bg-canvas hover:bg-brand/10 hover:text-brand border border-border transition-colors"
                          >
                            {pill.label}
                          </button>
                        ))}
                    </div>
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-ink mb-1.5">
                      Note (Optional)
                    </label>
                    <input
                      type="text"
                      value={noteInput}
                      onChange={(e) => setNoteInput(e.target.value)}
                      className="input-field w-full text-sm"
                      placeholder="e.g., Part payment 1, Cash / MoMo..."
                    />
                  </div>

                  <div className="p-3 rounded-lg bg-canvas border border-border text-xs text-muted">
                    {isExpense ? (
                      <span>
                        Recording this payment will immediately <strong className="text-danger">subtract {formatMoney(parseFloat(amountInput) || 0)}</strong> from your <strong>Money We Have</strong>.
                      </span>
                    ) : (
                      <span>
                        Recording this payment will immediately <strong className="text-success">add {formatMoney(parseFloat(amountInput) || 0)}</strong> to your <strong>Money We Have</strong>.
                      </span>
                    )}
                  </div>

                  <div className="flex items-center justify-end gap-2 pt-2">
                    <button
                      type="button"
                      onClick={onClose}
                      className="px-4 py-2 rounded-lg border border-border bg-card text-muted hover:text-ink text-xs font-semibold"
                    >
                      Cancel
                    </button>
                    <button
                      type="submit"
                      disabled={isLoading}
                      className="px-4 py-2 rounded-lg bg-success text-white hover:opacity-90 text-xs font-semibold inline-flex items-center gap-1.5 disabled:opacity-50"
                    >
                      <CheckCircle2 size={15} />
                      {isLoading
                        ? 'Saving...'
                        : parseFloat(amountInput) >= remaining
                          ? `Pay Full Balance (${formatMoney(remaining)})`
                          : `Record Part Payment (${formatMoney(parseFloat(amountInput) || 0)})`}
                    </button>
                  </div>
                </>
              )}
            </form>
          ) : (
            <form onSubmit={handleAdjustSave} className="space-y-4">
              <div>
                <label className="block text-xs font-semibold text-ink mb-1">
                  Set Total Amount Paid So Far (out of {formatMoney(total)})
                </label>
                <p className="text-[11px] text-muted mb-2">
                  Change how much of this item has been paid so far (e.g. if it was marked as fully paid by mistake, type the partial amount actually paid).
                </p>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  max={total}
                  value={setPaidInput}
                  onChange={(e) => setSetPaidInput(e.target.value)}
                  className="input-field w-full text-base font-bold tabular-nums"
                  required
                />
                <div className="flex flex-wrap gap-1.5 mt-2">
                  <button
                    type="button"
                    onClick={() => setSetPaidInput('0.00')}
                    className="px-2.5 py-1 rounded text-[11px] font-semibold bg-canvas border border-border hover:text-ink"
                  >
                    Set to 0 (Unpaid)
                  </button>
                  <button
                    type="button"
                    onClick={() => setSetPaidInput((total / 2).toFixed(2))}
                    className="px-2.5 py-1 rounded text-[11px] font-semibold bg-canvas border border-border hover:text-ink"
                  >
                    50% ({formatMoney(total / 2)})
                  </button>
                  <button
                    type="button"
                    onClick={() => setSetPaidInput(total.toFixed(2))}
                    className="px-2.5 py-1 rounded text-[11px] font-semibold bg-canvas border border-border hover:text-ink"
                  >
                    100% ({formatMoney(total)})
                  </button>
                </div>
              </div>

              <div className="flex items-center justify-between gap-2 pt-1">
                {onMarkUnpaid && paidSoFar > 0 && (
                  <button
                    type="button"
                    disabled={isLoading}
                    onClick={() => onMarkUnpaid(target.id, target.kind)}
                    className="px-3 py-2 rounded-lg border border-warn/40 bg-warn-bg text-warn text-xs font-semibold hover:opacity-90"
                  >
                    Reset to Unpaid (0 Paid)
                  </button>
                )}
                <button
                  type="submit"
                  disabled={isLoading}
                  className="btn-primary px-4 py-2 text-xs ml-auto"
                >
                  {isLoading ? 'Updating...' : 'Save Adjusted Paid Amount'}
                </button>
              </div>

              {/* Fix for already-marked-paid items where subtraction/addition didn't happen */}
              <div className="p-3.5 rounded-lg bg-warn-bg/40 border border-warn/30 space-y-2.5">
                <p className="text-xs font-semibold text-ink">
                  Already marked as Paid earlier, but {isExpense ? 'subtraction' : 'addition'} was not applied to your Money We Have?
                </p>
                <p className="text-[11px] text-muted">
                  If you marked this item as paid before setting your manual cash balance, click below to directly {isExpense ? `subtract ${formatMoney(paidSoFar > 0 ? paidSoFar : total)} from` : `add ${formatMoney(paidSoFar > 0 ? paidSoFar : total)} to`} your current Money We Have right now.
                </p>
                <button
                  type="button"
                  disabled={isLoading}
                  onClick={handleForceReapply}
                  className={`w-full py-2 px-3 rounded-lg text-xs font-semibold text-white transition-opacity hover:opacity-90 disabled:opacity-50 ${
                    isExpense ? 'bg-danger' : 'bg-success'
                  }`}
                >
                  {isExpense
                    ? `Subtract ${formatMoney(paidSoFar > 0 ? paidSoFar : total)} from Money We Have Now`
                    : `Add ${formatMoney(paidSoFar > 0 ? paidSoFar : total)} to Money We Have Now`}
                </button>
              </div>
            </form>
          )}

          {/* Installment History ("Bits" Paid) */}
          {target.payments && target.payments.length > 0 && (
            <div className="border-t border-border pt-4 space-y-2">
              <h4 className="text-xs font-semibold uppercase tracking-wider text-muted flex items-center gap-1.5">
                <History size={13} />
                Payment History ({target.payments.length})
              </h4>
              <div className="divide-y divide-border/60 rounded-lg border border-border bg-canvas/40 max-h-40 overflow-y-auto text-xs">
                {target.payments.map((p) => (
                  <div key={p.id} className="px-3 py-2 flex items-center justify-between gap-2">
                    <div>
                      <span className="font-medium text-ink">{formatDate(p.payment_date)}</span>
                      {p.note && <span className="text-muted"> · {p.note}</span>}
                      {p.created_by_name && (
                        <span className="block text-[10px] text-muted">By {p.created_by_name}</span>
                      )}
                    </div>
                    <span className="font-bold text-success tabular-nums">
                      {formatMoney(Number(p.amount))}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
