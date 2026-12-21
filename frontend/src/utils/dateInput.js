// Auto-format a typed date as DD-MM-YYYY: the user types digits
// only and the dashes are inserted for them (21122026 -> 21-12-2026).
// Non-digits are ignored, so pasting 21/12/2026 also works.
export function formatDateInput(value) {
    const digits = String(value || '').replace(/\D/g, '').slice(0, 8)
    if (digits.length <= 2) return digits
    if (digits.length <= 4) return `${digits.slice(0, 2)}-${digits.slice(2)}`
    return `${digits.slice(0, 2)}-${digits.slice(2, 4)}-${digits.slice(4)}`
}
