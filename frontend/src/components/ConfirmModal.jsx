import { useEffect, useRef, useState } from 'react'

/**
 * In-app confirmation dialog. Replaces native window.confirm, which
 * automation and some mobile browsers silently swallow, leaving the
 * user unsure whether the action happened.
 */
export default function ConfirmModal({
    title,
    message,
    confirmLabel = 'Confirm',
    cancelLabel = 'Cancel',
    danger = true,
    onConfirm,
    onCancel,
}) {
    const [busy, setBusy] = useState(false)
    const confirmRef = useRef(null)

    useEffect(() => {
        confirmRef.current?.focus()
        function onKey(e) {
            if (e.key === 'Escape' && !busy) onCancel()
        }
        document.addEventListener('keydown', onKey)
        return () => document.removeEventListener('keydown', onKey)
    }, [busy, onCancel])

    async function handleConfirm() {
        setBusy(true)
        try {
            await onConfirm()
        } finally {
            setBusy(false)
        }
    }

    return (
        <div className="modal-overlay" style={{ zIndex: 10000 }} onClick={() => !busy && onCancel()}>
            <div
                className="modal-box"
                role="alertdialog"
                aria-modal="true"
                aria-label={title}
                onClick={e => e.stopPropagation()}
                style={{ maxWidth: '420px' }}
            >
                <div className="modal-header">
                    <h2>{title}</h2>
                    <button className="close-btn" onClick={onCancel} disabled={busy} aria-label="Close">✕</button>
                </div>
                <div className="modal-body">
                    <p style={{ margin: 0, lineHeight: 1.55 }}>{message}</p>
                </div>
                <div className="modal-footer">
                    <button type="button" className="btn btn-ghost" onClick={onCancel} disabled={busy}>
                        {cancelLabel}
                    </button>
                    <button
                        type="button"
                        ref={confirmRef}
                        className={`btn ${danger ? 'btn-red' : 'btn-primary'}`}
                        onClick={handleConfirm}
                        disabled={busy}
                    >
                        {busy ? 'Working…' : confirmLabel}
                    </button>
                </div>
            </div>
        </div>
    )
}
