import { test as base, expect } from '@playwright/test'
import { spawn, type ChildProcess } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { basename, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const API = 'http://127.0.0.1:8999'
const BACKEND = fileURLToPath(new URL('../../../backend', import.meta.url))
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
        join(BACKEND, '.venv/bin/python'),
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

// Setup helpers: they speak to the API as the suite's teacher, for the parts of a test that are
// not what the test is about. What a user does in the spec goes through the UI instead.

export interface SetupStep { type: string; title: string; settings: unknown }

async function call<T>(b: Backend, method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(`${b.apiBase}${path}`, {
    method,
    headers: {
      Authorization: `Bearer ${b.teacherToken}`,
      ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  expect(res.ok, `${method} ${path} answered ${res.status}`).toBe(true)
  return (res.status === 204 ? undefined : await res.json()) as T
}

/** A class with its roster (one name per line): its id and class code. */
export async function createClass(b: Backend, name: string, roster: string[]): Promise<{ id: number; code: string }> {
  const made = await call<{ id: number; code: string }>(b, 'POST', '/api/teacher/classes', { name })
  await call(b, 'POST', `/api/teacher/classes/${made.id}/roster`, { text: roster.join('\n') })
  return { id: made.id, code: made.code }
}

export async function createLesson(b: Backend, title: string): Promise<number> {
  return (await call<{ id: number }>(b, 'POST', '/api/teacher/lessons', { title })).id
}

/** Upload a .pptx and wait until the (fake) conversion has finished. */
export async function uploadDeck(b: Backend, lid: number, file: string): Promise<void> {
  const form = new FormData()
  form.append('file', new Blob([readFileSync(file)]), basename(file))
  const res = await fetch(`${b.apiBase}/api/teacher/lessons/${lid}/deck`, {
    method: 'PUT',
    headers: { Authorization: `Bearer ${b.teacherToken}` },
    body: form,
  })
  expect(res.status, 'deck upload').toBe(202)
  await expect.poll(async () => {
    const d = await call<{ deck: { status: string } | null }>(b, 'GET', `/api/teacher/lessons/${lid}`)
    return d.deck?.status
  }, { message: 'deck conversion', timeout: 15_000 }).toBe('ready')
}

export async function setSteps(b: Backend, lid: number, steps: SetupStep[]): Promise<void> {
  await call(b, 'PUT', `/api/teacher/lessons/${lid}/steps`, { steps })
}

export async function startRun(b: Backend, lid: number, cid: number): Promise<number> {
  return (await call<{ id: number }>(b, 'POST', '/api/teacher/runs', { lesson_id: lid, class_id: cid })).id
}
