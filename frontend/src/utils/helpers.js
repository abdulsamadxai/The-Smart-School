/* ---- Stage helpers ---- */
export const STAGE_LABELS = {
    not_eligible: 'Not Eligible',
    criteria_passed: 'Criteria Passed',
    test_scheduled: 'Test Scheduled',
    awaiting_decision: 'Awaiting Decision',
    admitted: 'Admitted',
    not_admitted: 'Not Admitted',
}

export const STAGE_ORDER = [
    'inquiry',
    'criteria_passed',
    'not_eligible',
    'test_scheduled',
    'awaiting_decision',
    'admitted',
    'not_admitted',
]

export const KANBAN_COLUMNS = [
    { key: 'criteria_passed', label: 'Criteria Passed', color: 'var(--blue)' },
    { key: 'test_scheduled', label: 'Test Scheduled', color: 'var(--purple)' },
    { key: 'awaiting_decision', label: 'Awaiting Decision', color: 'var(--orange)' },
    { key: 'admitted', label: 'Admitted', color: 'var(--gold)' },
    { key: 'not_admitted', label: 'Not Admitted', color: 'var(--red)' },
    { key: 'not_eligible', label: 'Not Eligible', color: 'var(--muted)' },
]

export function stageBadgeClass(stage) {
    switch (stage) {
        case 'admitted': return 'badge-green'
        case 'not_admitted':
        case 'not_eligible': return 'badge-red'
        default: return 'badge-gray'
    }
}

// Backend timestamps are naive UTC (no timezone suffix). Treat them
// as UTC and always display in Pakistan time, wherever the browser is.
export function parseUtc(isoString) {
    if (!isoString) return null
    const s = String(isoString)
    const hasTz = /(Z|[+-]\d{2}:?\d{2})$/.test(s)
    const isDateTime = s.includes('T')
    return new Date(isDateTime && !hasTz ? `${s}Z` : s)
}

export function formatDate(isoString) {
    if (!isoString) return '—'
    try {
        return parseUtc(isoString).toLocaleDateString('en-PK', {
            day: '2-digit', month: 'short', year: 'numeric', timeZone: 'Asia/Karachi',
        })
    } catch { return isoString }
}

export function formatDateTime(isoString) {
    if (!isoString) return '—'
    try {
        const d = parseUtc(isoString)
        return d.toLocaleDateString('en-PK', {
            day: '2-digit', month: 'short', year: 'numeric', timeZone: 'Asia/Karachi',
        }) + ' ' + d.toLocaleTimeString('en-PK', {
            hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Karachi',
        })
    } catch { return isoString }
}

export function calcAge(dob) {
    if (!dob) return null
    const ms = Date.now() - new Date(dob).getTime()
    return (ms / (365.25 * 24 * 60 * 60 * 1000)).toFixed(1)
}
