import { test as base, expect } from '@playwright/test'
import { spawn, type ChildProcess } from 'node:child_process'
import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const API = 'http://127.0.0.1:8999'
const BACKEND = new URL('../../../backend', import.meta.url).pathname
const USERNAME = 'e2e'
const PASSWORD = 'e2e-pass'

export interface Backend {
  apiBase: string
  teacherToken: string
  username: string
  password: string
}

async function up(): Promise<boolean> {
  return fetch(`${API}/api/health`).then((r) => r.ok, () => false)
}

/** Stop the server and do not return until :8999 has stopped answering, so the next worker's
 *  "is the port free" check cannot see a dying server. SIGTERM, then SIGKILL after 5 s. */
async function stop(proc: ChildProcess): Promise<void> {
  if (proc.exitCode === null && proc.signalCode === null) {
    const exited = new Promise<void>((resolve) => proc.once('exit', () => resolve()))
    proc.kill()
    const timedOut = await Promise.race([
      exited.then(() => false),
      new Promise<boolean>((r) => setTimeout(() => r(true), 5000)),
    ])
    if (timedOut) {
      proc.kill('SIGKILL')
      await exited
    }
  }
  for (let i = 0; i < 40 && (await up()); i++) {
    await new Promise((r) => setTimeout(r, 250)) // port polling, up to 10 s
  }
}

export const test = base.extend<object, { backend: Backend }>({
  // Playwright requires the destructured first argument, even when empty.
  // oxlint-disable-next-line no-empty-pattern
  backend: [async ({}, use) => {
    // The teacher account lives in the database the server uses, so the fixture never adopts a
    // server that is already running: whatever is bound to :8999 might be a developer's real
    // instance. It fails loudly instead.
    if (await up()) {
      throw new Error('something is already bound to :8999 (a stale e2e server, or a dev backend). ' +
        'Stop it and re-run: lsof -i :8999')
    }
    const dir = mkdtempSync(join(tmpdir(), 'tlp-e2e-'))
    let proc: ChildProcess | undefined
    const cleanup = async () => {
      if (proc) await stop(proc)
      rmSync(dir, { recursive: true, force: true })
    }
    let token: string
    try {
      const env = {
        ...process.env,
        TLP_DATABASE_PATH: join(dir, 'e2e.sqlite'),
        TLP_FILES_DIR: join(dir, 'files'),
        TLP_ALLOWED_ORIGINS: 'http://localhost:5173',
        TLP_FAKE_CONVERTER: '1',
        // The suite's teacher is the admin, seeded by the server itself at start-up.
        TLP_ADMIN_USERNAME: USERNAME,
        TLP_ADMIN_PASSWORD: PASSWORD,
      }
      proc = spawn(
        '.venv/bin/python',
        ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8999'],
        { cwd: BACKEND, env, stdio: 'inherit' },
      )
      for (let i = 0; i < 40 && !(await up()); i++) {
        await new Promise((r) => setTimeout(r, 250)) // polling for the port, up to 10 s
      }
      // NOT a skip: a green run that executed nothing is worse than no run.
      expect(await up(), 'backend did not come up on :8999 within 10 s (does backend/.venv exist?)').toBe(true)
      const login = await fetch(`${API}/api/teacher/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username: USERNAME, password: PASSWORD }),
      })
      expect(login.ok, `teacher login failed (${login.status})`).toBe(true)
      token = ((await login.json()) as { token: string }).token
    } catch (err) {
      await cleanup()
      throw err
    }

    const backend: Backend = { apiBase: API, teacherToken: token, username: USERNAME, password: PASSWORD }
    try {
      await use(backend)
    } finally {
      await cleanup()
    }
  }, { scope: 'worker' }],
})

export { expect }
