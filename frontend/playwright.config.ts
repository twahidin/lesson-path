import { defineConfig, devices } from '@playwright/test'

export default defineConfig({
  testDir: './e2e',
  // These tests exist to catch what jsdom cannot see: CORS, iframe sandboxing and real
  // postMessage. Retries would hide flakiness that is itself the signal.
  retries: 0,
  // The backend fixture starts (at most) ONE real uvicorn on a fixed port against one SQLite
  // file. Two workers would race to bind :8999 and one would test against a server whose
  // database it did not create.
  workers: 1,
  use: {
    baseURL: 'http://localhost:5173',
    trace: 'retain-on-failure',
  },
  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'] } },
    // The event's devices are iPads. WebKit is Safari's engine; 1024x768 stands in for the
    // iPad's landscape viewport (device emulation proper is a Mobile Safari preset, which also
    // fakes touch and would change what the specs click).
    { name: 'webkit', use: { ...devices['Desktop Safari'], viewport: { width: 1024, height: 768 } } },
  ],
  webServer: {
    command: 'npm run dev -- --port 5173 --strictPort',
    url: 'http://localhost:5173',
    reuseExistingServer: false,
    env: { VITE_API_BASE: 'http://127.0.0.1:8999' },
  },
})
