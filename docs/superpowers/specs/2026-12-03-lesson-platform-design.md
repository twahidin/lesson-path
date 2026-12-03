# Lesson platform — design

**Status:** draft for approval, 2026-12-03.
**Decisions:** everything not marked "my call" was said by the teacher (Joe Tay, Computing,
CTSS) in the brainstorming conversation of 2026-12-03. "My call" marks what the builder's
assistant filled in; each can be overturned.
**Mockup:** the follow-along notes screens, `.superpowers/brainstorm/` in this folder
(`notes-module.html`; layout C was chosen).
**Starting point:** a selective copy of `~/Developer/design-thinking-workshop` (the workshop
tool, private repo `ctss-joetay/design-thinking-workshop`), §11.

## 1. Intent

The workshop tool proved one thing in real rooms: a teacher at the front switching every
device between slides and an activity, with a live view of what each group is doing, gives
quick insight into a class. It is welded to one subject and one method: four fixed stages
(Discuss, Ideate, Design and refine, Share), each with its own tables, routes and tab.

This platform keeps the room and makes the lesson modular. A teacher plans a day's lesson as a
**path of steps**; each step is one **module** (slides, an uploaded interactive, a discussion
board, a quiz, a Python runner, a spreadsheet). Alongside the whole path runs one optional
**follow-along handout** with blanks, which students fill in as the teacher presents (§8.2).
Students follow the path on their own devices; the teacher leads it and watches a dashboard. It
is subject-agnostic: nothing in a module knows it is teaching Computing.

The first user is one Computing teacher. Term 1 lessons are slides, fill-in-the-blank notes and
simple interactives; Term 2 is Python. The teacher's materials today are PowerPoint decks and
Word handouts, and the existing ones must come across.

## 2. Goals, non-goals, anti-goals

**Goals**

1. A teacher builds a lesson by uploading a PowerPoint deck and a Word handout they already
   have, adding interactives, and ordering the steps, in minutes, not an evening.
2. In class the teacher leads: every device follows the teacher's step and slide. The teacher
   can open a **stretch** of steps for students to work through at their own pace, then bring
   everyone back.
3. Students fill in the handout while the teacher presents; the handout follows the slides.
   Afterwards each student downloads their filled-in notes as a PDF, corrected once the
   teacher releases the answers.
4. An uploaded interactive reports what a student does in it (progress, score, events,
   completion) and the teacher's dashboard shows it live.
5. The dashboard shows, live and afterwards, where each student is and how they are doing, per
   lesson and across lessons, by named student.
6. Term 1 can be taught on it from the teacher's first lesson on it, mid-to-late January 2027
   (round 1, §13); Python is ready for Term 2 (round 3).

**Non-goals**

- Living inside CTSS Hub, or school single sign-on. Students sign in with a class code, their
  name and a PIN (§5). A link to the Hub by student ID may come later.
- Many schools, departments, or sharing lessons between teachers (round 1). Several teacher
  accounts exist (the workshop already has them), each teacher sees only their own classes and
  lessons (my call).
- Click animations and embedded video in imported slides (§8.1).
- Offline use, phones as a designed-for size, native apps.
- Grading or a markbook. Scores are for insight, not reports.

**Anti-goals** (would make it a failure even if it works)

- A student loses what they typed: reload, sleeping iPad, being brought back, or a network
  blip. (Carried over from the workshop.)
- A device and the server disagree about which step is open or locked.
- Student data leaves the platform through an uploaded interactive (§8.3).
- The teacher has to retype a handout or rebuild a deck to use it.
- Students see the answers before the teacher releases them.

## 3. Constraints

- **Time:** the teacher's first lesson on the platform is mid-to-late January 2027, six to
  seven weeks from this document, including the year-end holidays. Round 1a (§13) must be
  usable then; a trial with a few students before it is wanted if it can be arranged.
- **Stack:** what the workshop already runs and its builder knows (§4): FastAPI + SQLite on
  one process, Vite + React 19 + TypeScript, deployed to Railway from GitHub.
- **Scale:** one teacher's classes, a few at once at most, about 40 students each. The
  workshop's poll was measured at p95 3.9 ms with 150 devices at 1 Hz
  (`docs/verification/2026-10-31-plan-3-measurements.md` in the workshop repo).
- **Devices:** students' personal learning devices (iPads and laptops); iPad landscape is the
  design size, laptops get the same layout wider (my call, as the workshop). Students already
  open the teacher's Railway-hosted apps on school Wi-Fi (`*.up.railway.app` is not blocked).
  The CDNs that interactives may load from (§8.3) have not been tried on school Wi-Fi: check
  on a student device before the first lesson, and fall back to serving libraries from the
  platform if they are filtered.
- **Data:** student names and work are personal data. No approval is needed at CTSS to keep
  them on Railway (the teacher's word). Hosted in Railway's Singapore region (my call);
  deleting a class deletes its students and everything they wrote.

## 4. Approaches considered

| | Approach | Trade-off |
| --- | --- | --- |
| **A** | **New app from a selective copy of the workshop's code** | Gets sign-in, the live room, the slide player, the sealed frame for interactives, the board, the console shell, tests and the Railway setup for free. Two codebases drift; SQLite caps it at one process, enough for one teacher's classes, moved to Postgres if it ever goes school-wide. |
| B | Grow the workshop app into the platform | One codebase, but the workshop is live (every push to `main` deploys it), its four stages run through eleven migrations and every route, and its code-only groups fight class rosters. |
| C | Fresh build on another stack (Next.js + Postgres, pushed updates) | Cleaner at school scale; rebuilds everything A copies, with only weeks to the first lesson. |

**Picked: A.** The teacher first chose C, asked whether A was better, and switched to A on the
answer that time to Term 1 decides it and that C's gains (pushed updates, Postgres) are not
noticeable at one teacher's scale: a one-second poll moves a slide within a second.

## 5. People and sign-in

- **Admin:** one teacher account seeded from environment variables at every start, as the
  workshop's admin. Adds and removes teacher accounts.
- **Teacher:** signs in with username and password. Owns classes and lessons.
- **Class:** a name ("3A Computing 2027") and a six-character **class code** from the
  workshop's alphabet. The teacher uploads a roster once: a CSV or pasted list, one student per
  line, name and an optional student ID / register number. Adding and removing single students
  later is possible.
- **Student PIN:** four digits, generated per student when the roster is loaded (my call:
  generated, not chosen, because chosen PINs get forgotten). A printable **PIN sheet** per class
  (the workshop's codes sheet, reworked) and a reset per student in the console.
- **Student sign-in:** class code → tap your name in the list → PIN. Five wrong PINs lock that
  student for five minutes; the teacher can unlock (my call). A student in two classes has two
  identities (my call; fine for round 1).
- **Sessions:** the workshop's bearer tokens (32 random bytes, stored as SHA-256), in
  `sessionStorage`. Students 12 h, teachers 12 h (my call: a school day; the workshop's 36 h was
  for a weekend event). A student signs in again at home to fetch PDFs.

## 6. Lessons, runs and pacing

### 6.1 Lessons and runs

A **lesson** is a title and an ordered list of **steps**; each step has a module type, a title
and its module's settings. A lesson belongs to a teacher and to no class.

A **run** is one class doing one lesson ("Loops" with 3A on Monday). Each run keeps its own
answers, so the same lesson can be run with several classes and compared. A class has at most
one live run; a teacher may have several live (one per class). Ending a run makes it read-only;
reopening it is allowed (my call).

A lesson may be edited while it has runs only in ways that keep earlier answers meaningful:
adding steps and fixing typos, not deleting a blank someone answered (the builder decides the
exact rule; my call that it is strict rather than versioned in round 1).

### 6.2 Pacing: teacher-led, with open stretches

The run is in one of two states:

- **Following:** every device shows the teacher's **current step** (and, in a slides step, the
  current slide). Next and back move everyone. This is the workshop's Slides/Activity switch,
  generalised to any step.
- **Stretch open:** the teacher opens a contiguous run of steps (say 4 to 6). Students move
  through them with Next and Back at their own pace; each student's position is kept. Steps
  after the stretch are locked. **Bring everyone back** closes the stretch and puts every
  device on the step the teacher picks (by default the step after the stretch).

Rules (my calls unless noted):

- Nothing is lost when the class is brought back; reopening the stretch returns each student
  to their saved place and work.
- Steps before the current step or stretch are open read-only for review; after, locked. The
  step bar shows done, current, open and locked, as the workshop's tab bar does.
- A student who finishes the stretch sees "Done, wait for the class" and can review their own
  work.
- A late student lands on the current step, or in an open stretch at their saved position (its
  first step if they have none).
- The workshop's single room timer stays, for timing a stretch: presets, +2, clear. When it
  ends, the stretch stays open; it is a cue, not a lock (my call; the workshop's ended timer
  closed submissions, which does not fit a self-paced stretch).

### 6.3 What the projector shows

The teacher's console has a presenter view, full-screen for the projector, showing the current
slide (or the current step's class view, e.g. the board). The console's controls sit outside
it on the teacher's own screen, as the workshop's Room page does.

## 7. The module contract

Every module type supplies the same five things, so the room, the step bar and the dashboard
never special-case a type:

1. **Settings:** what the teacher sets when building the lesson (JSON, validated per type).
2. **Student view:** what a student sees in the step, given their saved state.
3. **Student state:** what is saved per student per step (JSON, plus the common fields
   progress 0–1, score / max, completed, updated time).
4. **Live summary:** one small object for the dashboard's class row (e.g. "24 / 31 done").
5. **Teacher views:** a dashboard detail panel and, where it makes sense, a projector view.

A new module is a new folder on each side and a row in one registry; nothing else changes.
That is what makes the platform "modular" and is the core of round 1's work.

**The handout is not a step.** A lesson has at most one handout, and it belongs to the lesson,
not to a step: it is reachable from a **Notes** button on every step, and step locks do not
apply to it (§8.2). It follows the same contract (settings, student view, state, summary,
teacher views) so the dashboard treats it like a module, but in its own column beside the steps.
This was said in the conversation: one handout per lesson, covering every slides step, one tap
away during an interactive.

**One deck per lesson** in round 1 (my call): a lesson has at most one slide deck, and each
slides step shows a range of it ("slides 1–8"), so a lesson reads slides → interactive →
slides from the one deck the teacher already has. Two decks in one lesson is later work.

## 8. Round 1 modules

### 8.1 Slides (from PowerPoint)

- **Upload:** the teacher uploads a `.pptx` (limit 50 MB, my call). A background job converts
  it with LibreOffice (headless) to PDF, then each page to an image (1920 px wide, plus a
  thumbnail). The console shows the slide count and thumbnails so a bad conversion is caught
  before class.
- **What is lost:** click animations are flattened (each slide shows its final state);
  embedded video and audio do not play. Fonts PowerPoint has and the server does not are
  substituted (metric-compatible ones are installed for the Office defaults); the thumbnails
  show the result. The upload page says this in one line.
- **Speaker notes** are read from the `.pptx` and shown in the teacher's console beside the
  current slide, never to students (my call).
- **HTML decks** (the workshop's format: one file, a `<section>` per slide) are still accepted,
  since the player exists (my call).
- **A slides step** is a range of the lesson's one deck (§7). Next on the last slide of the
  range moves to the next step.
- **Student view:** if the lesson has a handout, students see the handout (§8.2) with a
  "Show slide" button; otherwise the current slide image, following the teacher.

### 8.2 Follow-along notes (from Word)

The handout is one running document, chosen as layout C in the mockup.

- **Structure:** sections (a heading and its content), each tagged with the slide or slides it
  goes with. Content keeps headings, paragraphs, bold and italic, lists, tables, code (runs in a
  monospace font become code) and images. Complex layout (text boxes, columns) is flattened to
  the reading order.
- **Blanks:** each blank has its accepted answers (one or more) and a match-case flag, off by
  default. Checking ignores case (unless flagged), surrounding spaces and repeated spaces.
- **Import:** the teacher uploads the **teacher's copy** with answers written in and
  **highlighted** (any highlight colour; the teacher confirmed highlight marks answers and
  nothing else). Each highlighted stretch of text is one blank whose text is the answer
  (adjacent highlighted runs merge into one blank); `a / b` inside a highlighted stretch gives
  alternatives (my call). A student copy with `_____` lines and no answers imports as
  blanks with no answers, which the teacher fills in on the review screen (round 1), or the AI
  suggests (round 2).
- **Review screen:** the imported handout beside the slide thumbnails. The teacher ticks which
  slide each section goes with, edits any blank's answers and match-case flag, turns a selected
  word into a blank, and turns a blank back into text. It is not a text editor (my call): typos,
  tables and code are fixed in Word and the file re-uploaded. A re-upload keeps the slide ticks
  and answers already entered wherever a section's heading and a blank's surrounding text still
  match, and lists what it could not carry over. Round 1 is manual; round 2 adds AI suggestions
  for slide links and missing answers.
- **In class:** when the teacher shows slide *n*, every student's handout highlights the
  section(s) tagged with *n* and scrolls to it, unless the student scrolled away in the last
  few seconds (my call: do not yank a student who is fixing an earlier blank). Students can
  fill any blank in the handout at any time while the run is live and the answers are not yet
  released, whatever step the class is on and whether or not a stretch is open: the step
  locks of §6.2 do not apply to the handout. During a non-slides step it opens from the Notes
  button as a side panel. Every blank saves as it is typed (throttled), with a local draft so a
  reload loses nothing.
- **Answers:** students see no right or wrong until the teacher presses **Release answers**
  for the run. After release the handout shows corrections and becomes read-only (my call:
  otherwise students copy the shown answers in and the dashboard's picture changes after the
  fact). The teacher sees correctness live from the start.
- **Absent students and homework:** no work happens outside a live run in round 1 (my call).
  My notes lists every run of the student's class; for a run they missed, they can read the
  handout, with the answers once released, and download it. A self-paced catch-up mode is
  later work.
- **PDF:** a student's **My notes** page lists every run of their class, each with
  "Download PDF": the handout with their answers, their name, class, lesson and date; after
  release, wrong answers struck through with the right one beside, empty blanks marked. The
  teacher can download a class's PDFs as one zip. Generated on the server (WeasyPrint, my
  call), not cached (answers change until release).

### 8.3 Uploaded interactive

- **Upload:** one self-contained HTML file (limit 5 MB, my call). It runs in a sandboxed
  iframe with an opaque origin, as the workshop's prototypes do.
- **Network:** the page may load scripts, styles, fonts and images from the platform's own
  library route and from an allowlist of public CDNs (cdnjs, jsDelivr, unpkg; my call, since
  AI-written interactives commonly load a library from one). It may not `fetch`, open
  sockets, or submit forms (`connect-src 'none'`, `form-action 'none'`), so nothing a student
  does can leave except through the calls below. The interactive is told nothing about who the
  student is (my call).
- **Reporting calls,** injected before the page's own scripts (names may change in the plan;
  `lesson` is a placeholder):

  ```js
  lesson.progress(0.6)                       // fraction 0..1
  lesson.score(7, 10)                        // points, max
  lesson.event("set_angle", { deg: 30 })     // name ≤ 64 chars, data ≤ 2 KB JSON
  lesson.complete()
  await lesson.save(state)                   // JSON ≤ 64 KB per student per step
  const state = await lesson.load()          // null the first time
  ```

  They travel by `postMessage` to the lesson page, which validates them (as the workshop's
  `bridge.ts` does) and sends them to the server under the student's token. Events beyond 10
  per second per student are dropped and counted (my call). Calls outside a live run (teacher
  preview, read-only review) resolve without storing.
- **An interactive that makes no calls** still works; the dashboard shows opened and time
  spent.
- **Writing one:** the upload page carries a paragraph to paste into whichever AI writes the
  interactive, and a downloadable starter file that uses every call. The teacher's own
  `classroom-interactive-builder` skill can include the paragraph.
- **Preview:** after upload the teacher can play the interactive with a side panel listing
  each call as it arrives, so they know what it reports before class.
- **Dashboard:** per student, progress bar, score, completed, last event and when; the
  student's event list on tap; class summary of completion, mean score, and counts per event
  name.

## 9. The dashboard

- **Live run:** one row per student (online dot, current step, stuck flag after N minutes with
  no activity, my call N = 5), one column per step with a status cell (not started, in
  progress, done) and the module's live summary, and a Notes column for the handout (blanks
  filled, % correct). Selecting a step opens its module's detail
  panel: the handout's per-blank % correct and most common wrong answer with who wrote it; the
  interactive's per-student progress and events.
- **After the run:** the same views, frozen, plus CSV export.
- **One student:** every run they took part in, with handout % correct, interactive scores,
  and steps completed. (Round 1 shows the list; trends and comparisons between classes are
  round 2.)
- Updated by the same one-second poll as the room (§10).

## 10. Live updates and storage

- **Polling, as the workshop:** students poll once a second while visible (4 s hidden); a run
  revision and a per-student revision mean an unchanged poll is one indexed read. The teacher's
  console polls a dashboard snapshot rebuilt once per revision. `server_time` drives timers.
- **One process, one replica, SQLite in WAL on a Railway volume**, with the workshop's
  in-process write lock and job pool. Conversion and PDF jobs share the pool with their own
  small concurrency (my call: 2), so an upload never delays a poll.
- **Files** (slide images, interactives, uploaded originals) live on the volume, named by
  content hash; SQLite holds their metadata (my call; the workshop kept its deck in SQLite,
  which does not scale to slide images).
- **Data model sketch** (the builder owns the details): `teachers`, `sessions`, `classes`,
  `students` (class, name, student ID, PIN hash, lock), `lessons`, `steps` (lesson, position,
  type, title, settings JSON), `files`, `slide_decks` / `slides`, `handouts` / `handout_sections`
  / `blanks`, `runs` (lesson, class, state, current step and slide, stretch from/to, timer,
  answers released, rev), `student_step_state` (run, student, step, state JSON, progress,
  score, max, completed, timestamps), `blank_answers` (run, student, blank, value, correct),
  `interactive_events` (run, student, step, name, data JSON, at).

## 11. What is copied from the workshop, and what is not

**Copied and adapted:** settings and config; the database layer, migrations runner and write
lock; tokens, passwords and sessions; codes; presence; the admin and facilitator accounts
(renamed teachers); the timer; the job pool; the revision-cached snapshot pattern; the deck
upload and player (extended with image slides); the runtime's network-blocking page header and
the `postMessage` bridge (re-pointed at the reporting calls); CORS and the API dependencies;
the CLI; the AI provider layer with its fake provider (used from round 2); the discussion
notes, stars and composer (round 2's board). On the front end: the API client, auth, poll,
drafts, theme and tokens, dialogs, the console shell, login, accounts and codes-sheet pages,
the timer panel, test setup, and the Playwright harness.

**Not copied:** How Might We cards and the focus line, ideas, votes and picks, the prompt
wizard, AI app building and refining, prototypes and the gallery, share links, AI pictures and
cut-outs, the export (rewritten for runs).

The workshop repository is not changed. The new repository starts with its own history; its
`CLAUDE.md` restates the workshop rules that still hold (tokens, polling, one worker, TDD,
every assertion must be able to fail, no hardcoded colours) and drops the rest.

## 12. Later modules (own short design before each round)

- **Discussion board (round 2):** the workshop's post-its and stars, whole-class by default,
  with an optional split into groups; a teacher prompt at the top; names visible to the teacher
  and optionally hidden from classmates; a projector view.
- **Quiz (round 2):** multiple choice, short answer and numeric questions, auto-checked as the
  handout's blanks are; live results per question; answers released by the teacher.
- **Python runner (round 3, before Term 2):** Python in the student's browser (Pyodide), so a
  class running code puts no load on the server; starter code, optional checks, and the
  dashboard showing runs, errors, checks passed and each student's code.
- **Spreadsheet (later):** a spreadsheet with formulas in the browser, with checked cells.

## 13. Delivery

| Round | When | What |
| --- | --- | --- |
| 1a | Before the first lesson, mid-to-late January 2027 | The copy trimmed to its base; teachers, classes, rosters, PIN sign-in; lessons and runs; teacher-led pacing and stretches; slides from PowerPoint; follow-along notes from Word with the review screen, slide following and release; uploaded interactives with reporting; the live dashboard; deployed to Railway with a dry run, and a trial with a few students if it can be arranged |
| 1b | Weeks 2–3 after the first lesson | The PDF download (students' answers are saved from day one); the interactive preview panel; the one-student view across runs; CSV export; HTML decks |
| 2 | During Term 1 | Discussion board; quiz; AI suggestions on handout import; per-student trends and class comparison |
| 3 | Before Term 2 | Python runner |
| Later | — | Spreadsheet |

Round 1 builds the two imports early (my call): PowerPoint conversion and Word answer
extraction are the parts most likely to surprise, and real files from the teacher are the test.

## 14. Left open

**From the teacher:**

- One or two real PowerPoint decks and their Word teacher's copies, in `samples/` in this
  folder. The imports are built and tested against them; until they arrive, the builder works
  from made-up files.

**Left to the builder:**

- The plan's slicing of round 1, names in code and the reporting call names.
- How strict lesson edits are while runs exist (§6.1).
- The docx-to-HTML conversion library and how monospace runs are detected.
- The visual design: start from the workshop's tokens with a neutral palette; the product name
  is one string, so it is cheap to rename.
- Whether the new repository lives under `ctss-joetay` on GitHub, and the Railway project's
  name (the teacher's word before the first push).
