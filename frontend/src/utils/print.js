/**
 * Print a DOM node in a hidden iframe instead of window.print() on the
 * whole app. Printing the app page left the sidebar unresponsive after
 * the print dialog in some browsers; an iframe keeps the app untouched
 * and navigation keeps working when the dialog closes.
 */
export function printElement(element, title = 'Print') {
    if (!element) return Promise.resolve(false)
    return new Promise((resolve) => {
        const iframe = document.createElement('iframe')
        iframe.style.position = 'fixed'
        iframe.style.right = '0'
        iframe.style.bottom = '0'
        iframe.style.width = '0'
        iframe.style.height = '0'
        iframe.style.border = '0'
        iframe.style.pointerEvents = 'none'
        iframe.setAttribute('aria-hidden', 'true')
        document.body.appendChild(iframe)

        const clone = element.cloneNode(true)
        clone.style.display = 'block'
        const html = `<!DOCTYPE html><html><head><meta charset="utf-8">
            <base href="${window.location.origin}/">
            <title>${title}</title>
            <style>
                html, body { margin: 0; padding: 0; background: #fff; }
                .print-only, .print-mode { display: block !important; }
            </style>
            </head><body>${clone.outerHTML}</body></html>`

        let done = false
        const cleanup = (ok) => {
            if (done) return
            done = true
            window.removeEventListener('focus', onWindowFocus)
            setTimeout(() => iframe.remove(), 300)
            // Give focus back to the app so sidebar navigation works
            // immediately after the print dialog closes.
            window.focus()
            resolve(ok)
        }
        // Some browsers never fire afterprint in an iframe; returning
        // focus to the app window means the dialog has closed.
        const onWindowFocus = () => setTimeout(() => cleanup(true), 300)
        window.addEventListener('focus', onWindowFocus)

        iframe.onload = async () => {
            const win = iframe.contentWindow
            if (!win) return cleanup(false)
            // Wait for logo/images so they are not blank on paper.
            const images = [...win.document.images]
            await Promise.all(images.map(img => img.complete
                ? Promise.resolve()
                : new Promise(r => { img.onload = r; img.onerror = r })))
            win.addEventListener('afterprint', () => cleanup(true), { once: true })
            win.focus()
            win.print()
            // Some browsers never fire afterprint in an iframe.
            setTimeout(() => cleanup(true), 60000)
        }
        iframe.srcdoc = html
    })
}
