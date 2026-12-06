import { fileURLToPath } from 'node:url'
import type { Page } from '@playwright/test'
import { test, expect, createClass, createLesson, uploadDeck, setSteps, startRun } from './fixtures/backend'

const DECK = fileURLToPath(new URL('./fixtures/three-slides.pptx', import.meta.url))
// The student's poll is 1 s while visible: a teacher action needs a few seconds to show up.
const SYNC = { timeout: 8_000 }

async function signInStudent(page: Page, code: string, name: string, pin: string) {
  await page.goto('/')
  await page.getByLabel('Class code').fill(code)
  await page.getByRole('button', { name: 'Continue' }).click()
  await page.getByRole('button', { name: name, exact: true }).click()
  for (const d of pin) await page.getByRole('button', { name: d, exact: true }).click()
}

test('a whole lesson: build it, lead it, follow it, stretch it, bring everyone back', async ({ browser, backend }) => {
  const teacherCtx = await browser.newContext()
  const studentCtx = await browser.newContext()
  try {
    const teacher = await teacherCtx.newPage()
    const student = await studentCtx.newPage()

    // Teacher signs in through the form.
    await teacher.goto('/teacher/login')
    await teacher.getByLabel('Username').fill(backend.username)
    await teacher.getByLabel('Password').fill(backend.password)
    await teacher.getByRole('button', { name: 'Sign in' }).click()
    await expect(teacher.getByRole('heading', { name: 'Your workspace' })).toBeVisible()

    // A class, from a pasted roster.
    await teacher.goto('/teacher/classes')
    await teacher.getByLabel('Class name').fill('Class 7A')
    await teacher.getByRole('button', { name: 'Create class' }).click()
    await teacher.getByRole('link', { name: 'Class 7A' }).click()
    await teacher.getByRole('textbox', { name: 'Roster' }).fill('Alice Tan\nBen Lim')
    await teacher.getByRole('button', { name: 'Import' }).click()
    await expect(teacher.getByRole('cell', { name: 'Alice Tan', exact: true })).toBeVisible()
    await expect(teacher.getByRole('cell', { name: 'Ben Lim', exact: true })).toBeVisible()

    // The PIN sheet carries the code and each PIN.
    await teacher.getByRole('link', { name: 'PIN sheet' }).click()
    const code = (await teacher.locator('.pin-sheet-code').innerText()).trim()
    expect(code).toMatch(/^[A-Z2-9]{6}$/)
    const pin = (await teacher.getByRole('row', { name: /Alice Tan/ }).locator('.pin').innerText()).trim()
    expect(pin).toMatch(/^\d{4}$/)

    // A lesson with the deck and two steps.
    await teacher.goto('/teacher/lessons')
    await teacher.getByLabel('Lesson title').fill('Photosynthesis')
    await teacher.getByRole('button', { name: 'Create lesson' }).click()
    await teacher.getByRole('link', { name: 'Photosynthesis' }).click()
    // the lesson editor has two file inputs since the Word handout: name the PowerPoint one
    await teacher.locator('input[type=file][accept=".pptx"]').setInputFiles(DECK)
    const deck = teacher.getByRole('region', { name: 'Slides' })
    for (const n of [1, 2, 3]) await expect(deck.getByRole('img', { name: `Slide ${n}`, exact: true })).toBeVisible({ timeout: 15_000 })

    await teacher.getByRole('button', { name: 'Add slides step' }).click()
    await teacher.getByLabel('Step 1 title').fill('Intro')
    await teacher.getByLabel('Step 1 first slide').fill('1')
    await teacher.getByLabel('Step 1 last slide').fill('2')
    await teacher.getByRole('button', { name: 'Add slides step' }).click()
    await teacher.getByLabel('Step 2 title').fill('Practice')
    await teacher.getByLabel('Step 2 first slide').fill('3')
    await teacher.getByLabel('Step 2 last slide').fill('3')
    await teacher.getByRole('button', { name: 'Save steps' }).click()
    await expect(teacher.getByRole('status').filter({ hasText: 'Saved.' })).toBeVisible()

    // Start it with the class.
    await teacher.getByRole('button', { name: 'Start with a class' }).click()
    await teacher.getByRole('button', { name: 'Start lesson' }).click()
    await expect(teacher).toHaveURL(/\/teacher\/runs\/\d+$/)
    await expect(teacher.getByText('Step 1 of 2')).toBeVisible()

    // The projector window inherits the signed-in session (no redirect to the login page).
    const popup = teacher.context().waitForEvent('page')
    await teacher.getByRole('button', { name: 'Open projector view' }).click()
    const projector = await popup
    await expect(projector.getByRole('img', { name: 'Slide 1' })).toBeVisible()
    await expect(projector).toHaveURL(/\/teacher\/runs\/\d+\/present$/)
    await projector.close()

    // The student signs in and follows.
    await signInStudent(student, code, 'Alice Tan', pin)
    await expect(student.getByRole('img', { name: 'Slide 1' })).toBeVisible()

    // The teacher presses Next; the student's slide follows.
    await teacher.getByRole('button', { name: 'Next', exact: true }).click()
    await expect(student.getByRole('img', { name: 'Slide 2' })).toBeVisible(SYNC)

    // A stretch over both steps: the student works at their own pace.
    await teacher.getByLabel('First step').selectOption('0')
    await teacher.getByLabel('Last step').selectOption('1')
    await teacher.getByRole('button', { name: 'Open a stretch' }).click()
    await expect(teacher.getByText('Students are working through steps 1–2')).toBeVisible()
    const next = student.getByRole('button', { name: 'Next', exact: true })
    await expect(next).toBeVisible(SYNC)
    await next.click()
    await expect(student.getByRole('heading', { name: 'Practice' })).toBeVisible()
    await expect(student.getByRole('img', { name: 'Slide 3' })).toBeVisible()
    await next.click()
    await expect(student.getByRole('heading', { name: 'Done. Wait for the class.' })).toBeVisible()

    // The dashboard shows the student online and done.
    const dash = teacher.getByRole('region', { name: 'Class dashboard' })
    await expect(dash.getByRole('row', { name: /Alice Tan online Done/ })).toBeVisible({ timeout: 10_000 })
    await expect(dash.getByRole('heading', { name: '1 of 2 online' })).toBeVisible()

    // Bring everyone back to the teacher's step.
    await teacher.getByLabel('Bring them back to').selectOption('0')
    await teacher.getByRole('button', { name: 'Bring everyone back' }).click()
    await expect(student.getByRole('heading', { name: 'Intro' })).toBeVisible(SYNC)
    await expect(student.getByRole('img', { name: 'Slide 1' })).toBeVisible()
    await expect(student.getByRole('heading', { name: 'Done. Wait for the class.' })).toHaveCount(0)
    await expect(student.getByRole('button', { name: 'Next', exact: true })).toHaveCount(0)
  } finally {
    await teacherCtx.close()
    await studentCtx.close()
  }
})

test('a lesson set up through the API reaches a student', async ({ browser, backend }) => {
  const cls = await createClass(backend, 'Class 7B', ['Cara Ng'])
  const lid = await createLesson(backend, 'Setup check')
  await uploadDeck(backend, lid, DECK)
  await setSteps(backend, lid, [{ type: 'slides', title: 'All', settings: { first: 1, last: 3 } }])
  await startRun(backend, lid, cls.id)

  // The student needs the PIN: the teacher's class view has it.
  const res = await fetch(`${backend.apiBase}/api/teacher/classes/${cls.id}`, {
    headers: { Authorization: `Bearer ${backend.teacherToken}` },
  })
  const { students } = (await res.json()) as { students: { name: string; pin: string }[] }
  const ctx = await browser.newContext()
  try {
    const page = await ctx.newPage()
    await signInStudent(page, cls.code, 'Cara Ng', students[0].pin)
    await expect(page.getByRole('heading', { name: 'All' })).toBeVisible()
    await expect(page.getByRole('img', { name: 'Slide 1' })).toBeVisible()
  } finally {
    await ctx.close()
  }
})
