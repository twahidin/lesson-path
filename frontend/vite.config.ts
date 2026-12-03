import react from '@vitejs/plugin-react'
import { loadEnv } from 'vite'
import { defineConfig } from 'vitest/config'

// `api.ts` falls back to http://localhost:8000 when VITE_API_BASE is absent, which is right
// for `npm run dev` and silently wrong in a deployed bundle: every device would call itself.
// Vite inlines the variable at build time, so build time is the only place to catch it.
export default defineConfig(({ mode }) => {
  if (mode === 'production' && !loadEnv(mode, process.cwd(), 'VITE_').VITE_API_BASE) {
    throw new Error(
      'VITE_API_BASE must be set for a production build (the Railway origin, no trailing slash)',
    )
  }
  return {
    plugins: [react()],
    test: {
      environment: 'jsdom',
      // e2e/ is Playwright's; vitest must not try to run it.
      include: ['src/**/*.test.{ts,tsx}'],
      setupFiles: ['src/test/setup.ts'],
      globals: false,
      // api.ts and the MSW handlers must agree on this origin.
      env: { VITE_API_BASE: 'http://localhost:8000' },
      // Node >= 22 ships its own global sessionStorage/localStorage stub that
      // shadows jsdom's; without this flag auth.test.ts fails with a TypeError
      // before it asserts anything.
      execArgv: ['--no-experimental-webstorage'],
    },
  }
})
