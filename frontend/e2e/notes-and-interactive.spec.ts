import { fileURLToPath } from 'node:url'
import type { Page } from '@playwright/test'
import { test, expect } from './fixtures/backend'

const fixture = (name: string) => fileURLToPath(new URL(`./fixtures/${name}`, import.meta.url))
const DECK = fixture('three-slides.pptx')
// Built once by backend/scripts/make_e2e_handout.py: two sections, one blank each (for, while).
const HANDOUT = fixture('handout.docx')
const INTERACTIVE = fixture('interactive.html')
// The student's poll is 1 s while visible: a teacher action needs a few seconds to show up.
const SYNC = { timeout: 10_000 }

async function signInStudent(page: Page, code: string, name: string, pin: string) {
  await page.goto('/')
  await page.getByLabel('Class code').fill(code)
  await page.getByRole('button', { name: 'Continue' }).click()
  await page.getByRole('button', { name: name, exact: true }).click()
  for (const d of pin) await page.getByRole('button', { name: d, exact: true }).click()
}

test('a lesson with notes and an interactive: build it, fill the handout, finish the page, release the answers',
  async ({ browser, backend }) => {
    const teacherCtx = await browser.newContext()
    const studentCtx = await browser.newContext()
    try {
      const teacher = await teacherCtx.newPage()
      const student = await studentCtx.newPage()

      // The teacher signs in and sets up a class with one student.
      await teacher.goto('/teacher/login')
      await teacher.getByLabel('Username').fill(backend.username)
      await teacher.getByLabel('Password').fill(backend.password)
      await teacher.getByRole('button', { name: 'Sign in' }).click()
      await expect(teacher.getByRole('heading', { name: 'Your workspace' })).toBeVisible()

      await teacher.goto('/teacher/classes')
      await teacher.getByLabel('Class name').fill('Class 8C')
      await teacher.getByRole('button', { name: 'Create class' }).click()
      await teacher.getByRole('link', { name: 'Class 8C' }).click()
      await teacher.getByRole('textbox', { name: 'Roster' }).fill('Dana Koh')
      await teacher.getByRole('button', { name: 'Import' }).click()
      await expect(teacher.getByRole('cell', { name: 'Dana Koh', exact: true })).toBeVisible()
      await teacher.getByRole('link', { name: 'PIN sheet' }).click()
      const code = (await teacher.locator('.pin-sheet-code').innerText()).trim()
      const pin = (await teacher.getByRole('row', { name: /Dana Koh/ }).locator('.pin').innerText()).trim()
      expect(code).toMatch(/^[A-Z2-9]{6}$/)
      expect(pin).toMatch(/^\d{4}$/)

      // 1. The teacher builds the lesson: the deck, the handout, slide 1 for section 1, an answer set.
      await teacher.goto('/teacher/lessons')
      await teacher.getByLabel('Lesson title').fill('Loops with notes')
      await teacher.getByRole('button', { name: 'Create lesson' }).click()
      await teacher.getByRole('link', { name: 'Loops with notes' }).click()
      await teacher.locator('input[type=file][accept=".pptx"]').setInputFiles(DECK)
      const deck = teacher.getByRole('region', { name: 'Slides' })
      for (const n of [1, 2, 3]) {
        await expect(deck.getByRole('img', { name: `Slide ${n}`, exact: true })).toBeVisible({ timeout: 15_000 })
      }
      await teacher.locator('input[type=file][accept=".docx"]').setInputFiles(HANDOUT)
      await expect(teacher.getByText('2 blanks in 2 sections')).toBeVisible()
      await teacher.getByRole('link', { name: 'Review the handout' }).click()

      const slide1 = teacher.getByRole('button', { name: 'Slide 1 for Counting loops' })
      await slide1.click()
      await expect(slide1).toHaveAttribute('aria-pressed', 'true')
      await teacher.getByRole('button', { name: 'Blank 1: for' }).click()
      await teacher.getByLabel('Answers, one per line').fill('for\nfor loop')
      await teacher.getByRole('button', { name: 'Save', exact: true }).click()
      await expect(teacher.getByRole('button', { name: 'Blank 1: for / for loop' })).toBeVisible()
      await teacher.getByRole('link', { name: 'Back to the lesson' }).click()

      // A slides step for the deck, then the interactive step with its page.
      await teacher.getByRole('button', { name: 'Add slides step' }).click()
      await teacher.getByLabel('Step 1 title').fill('Loops')
      await teacher.getByLabel('Step 1 first slide').fill('1')
      await teacher.getByLabel('Step 1 last slide').fill('1')
      await teacher.getByRole('button', { name: 'Add interactive step' }).click()
      await teacher.getByLabel('Step 2 title').fill('Check')
      await teacher.getByLabel('Step 2 HTML file').setInputFiles(INTERACTIVE)
      await expect(teacher.locator('.interactive-file')).toBeVisible()
      await teacher.getByRole('button', { name: 'Save steps' }).click()
      await expect(teacher.getByRole('status').filter({ hasText: 'Saved.' })).toBeVisible()

      // Start it with the class.
      await teacher.getByRole('button', { name: 'Start with a class' }).click()
      // the suite shares one backend: pick this test's class, not the first one listed
      await teacher.getByRole('region', { name: 'Start with a class' }).getByRole('combobox').selectOption({ label: 'Class 8C' })
      await teacher.getByRole('button', { name: 'Start lesson' }).click()
      await expect(teacher).toHaveURL(/\/teacher\/runs\/\d+$/)
      await expect(teacher.getByText('Step 1 of 2')).toBeVisible()

      // 2. The student signs in, sees section 1 marked current, types a (wrong) answer and keeps it.
      await signInStudent(student, code, 'Dana Koh', pin)
      // with a handout the slide sits behind "Show slide"; the notes are the page
      await expect(student.getByRole('button', { name: 'Show slide' })).toBeVisible()
      await expect(student.locator('section[aria-current="true"]')).toContainText('Now on screen')
      await expect(student.locator('section[aria-current="true"]')).toContainText('Counting loops')
      await student.getByRole('textbox', { name: 'Blank 1' }).fill('loop')
      // The save has landed once the status reads Saved again: only then does a reload prove
      // the answer is on the server, not just in the draft.
      await expect(student.getByText('Saving…')).toHaveCount(0, SYNC)
      await expect(student.getByText('Saved', { exact: true })).toBeVisible(SYNC)
      await student.reload()
      await expect(student.getByRole('textbox', { name: 'Blank 1' })).toHaveValue('loop', SYNC)

      // 3. The dashboard: one of two blanks filled, none right.
      const dash = teacher.getByRole('region', { name: 'Class dashboard' })
      await expect(dash.getByRole('row', { name: /Dana Koh/ })).toContainText('1 of 2 · 0 right', SYNC)

      // 4. The interactive: the teacher moves on, the student finishes inside the frame.
      await teacher.getByRole('button', { name: 'Next', exact: true }).click()
      await expect(teacher.getByText('Step 2 of 2')).toBeVisible()
      const frame = student.frameLocator('iframe[title="Check"]')
      await expect(frame.getByRole('button', { name: 'Finish' })).toBeVisible(SYNC)
      await frame.getByRole('button', { name: 'Finish' }).click()
      const row = dash.getByRole('row', { name: /Dana Koh/ })
      await expect(row).toContainText('1/1', SYNC)
      await expect(row).toContainText('Done', SYNC)

      // 5. Release: the answer is shown and the handout is read-only.
      await teacher.getByRole('button', { name: 'Release answers' }).click()
      await teacher.getByRole('button', { name: 'Release', exact: true }).click()
      await expect(teacher.getByRole('status').filter({ hasText: 'Answers released' })).toBeVisible()
      // the handout sits in the Notes panel beside the interactive
      await student.getByRole('button', { name: 'Notes' }).click()
      await expect(student.getByText('Answer: for', { exact: true })).toBeVisible(SYNC)
      await expect(student.getByText('Your teacher has released the answers.')).toBeVisible()
      await expect(student.getByRole('textbox', { name: 'Blank 1' })).toHaveCount(0)
    } finally {
      await teacherCtx.close()
      await studentCtx.close()
    }
  })
