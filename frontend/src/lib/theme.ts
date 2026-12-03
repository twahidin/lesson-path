export type Theme = 'light' | 'dark'

// The one allowed localStorage use: the theme is a per-device convenience, not a credential.
const KEY = 'tlp.theme'

function stored(): Theme | null {
  try {
    const v = localStorage.getItem(KEY)
    return v === 'light' || v === 'dark' ? v : null
  } catch { return null } // storage can be blocked; the theme still works for this page load
}

function preferred(): Theme {
  return typeof window.matchMedia === 'function' && window.matchMedia('(prefers-color-scheme: dark)').matches
    ? 'dark' : 'light'
}

export const currentTheme = (): Theme =>
  document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light'

function apply(t: Theme): void {
  document.documentElement.dataset.theme = t
}

/** Stamp data-theme on <html>: the saved choice, else the OS preference. */
export function initTheme(): Theme {
  const t = stored() ?? preferred()
  apply(t)
  return t
}

export function toggleTheme(): Theme {
  const t: Theme = currentTheme() === 'dark' ? 'light' : 'dark'
  apply(t)
  try { localStorage.setItem(KEY, t) } catch { /* see stored() */ }
  return t
}
