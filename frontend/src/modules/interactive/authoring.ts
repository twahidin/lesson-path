/** What a teacher gives whichever AI writes an interactive for them (spec §8.3, "Writing one").
 *  It states the frame's limits (`interactives.POLICY` on the server, and a sandbox without
 *  `allow-same-origin`): browser storage and cookies throw there, pictures come inline or from
 *  the three CDNs, and sound only inline (`media-src data: blob:`). */
export const AI_PARAGRAPH =
  'Write this interactive as one self-contained HTML file. You may load libraries only from ' +
  'cdnjs.cloudflare.com, cdn.jsdelivr.net or unpkg.com, and fonts from Google Fonts; it cannot ' +
  'fetch anything or send data anywhere. Put pictures in the file as data: URLs or load them ' +
  'from those three sites, and put sounds in the file as data: URLs. Do not use localStorage, ' +
  'sessionStorage, cookies or IndexedDB: in the lesson they throw an error. The lesson platform ' +
  'gives the page a `lesson` object. Report what the student does with it: `lesson.progress(f)` ' +
  'with a fraction from 0 to 1; `lesson.score(points, max)`; `lesson.event(name, data)` for a ' +
  'notable action (a name up to 64 characters, data a small JSON object under 2 KB, at most 10 a ' +
  'second); `lesson.complete()` when the student finishes. `await lesson.save(state)` keeps a ' +
  'JSON object up to 64 KB for this student, and `await lesson.load()` gives it back (`null` the ' +
  'first time), so the student can come back to their work: use these instead of browser ' +
  'storage, and save when something meaningful changes (an answer checked, a part finished), ' +
  "not on every keystroke. Never ask for the student's name. The page must still work if " +
  '`lesson` calls do nothing (opened on its own). Do not declare your own variable called `lesson`.'

/** A small interactive that uses every call: a slider reports progress, a three-question check
 *  reports a score and an event, the answers are saved and loaded back, and Finish completes it.
 *  Opened on its own it still works, with `lesson` standing in. */
export const STARTER_HTML = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Angles: a starter interactive</title>
<style>
  body { font-family: system-ui, sans-serif; max-width: 40rem; margin: 2rem auto; padding: 0 1rem; line-height: 1.5; }
  fieldset { margin: 0 0 1rem; border-radius: 8px; }
  input[type="text"] { font: inherit; width: 6rem; }
  button { font: inherit; padding: 0.5rem 1rem; margin-right: 0.5rem; }
  #result { font-weight: 600; }
</style>
</head>
<body>
<h1>Angles</h1>
<p><label>How much of the diagram have you explored? <input id="explored" type="range" min="0" max="100" value="0"></label></p>
<form id="quiz">
  <fieldset><legend>1. How many degrees are in a right angle?</legend><input type="text" name="q1" inputmode="numeric"></fieldset>
  <fieldset><legend>2. How many degrees are on a straight line?</legend><input type="text" name="q2" inputmode="numeric"></fieldset>
  <fieldset><legend>3. How many degrees are around a point?</legend><input type="text" name="q3" inputmode="numeric"></fieldset>
  <button type="submit">Check</button><button type="button" id="finish">Finish</button>
</form>
<p id="result" role="status"></p>
<script>
// Opened on its own, outside a lesson, there is no \`lesson\`: stand in for it so the page still works.
if (!window.lesson) {
  window.lesson = { progress() {}, score() {}, event() {}, complete() {}, save: async () => {}, load: async () => null };
}
const ANSWERS = { q1: '90', q2: '180', q3: '360' };
const quiz = document.getElementById('quiz');
const slider = document.getElementById('explored');
const result = document.getElementById('result');

function answers() {
  const given = {};
  for (const name of Object.keys(ANSWERS)) given[name] = quiz.elements[name].value.trim();
  return given;
}

function keep() {
  lesson.save({ answers: answers(), explored: Number(slider.value) })
    .catch(() => { result.textContent = 'Your work could not be saved just now.'; });
}

slider.addEventListener('change', () => {
  lesson.progress(slider.value / 100);
  keep();
});

quiz.addEventListener('submit', (e) => {
  e.preventDefault();
  const given = answers();
  const right = Object.keys(ANSWERS).filter((name) => given[name] === ANSWERS[name]).length;
  result.textContent = right + ' of 3 right';
  lesson.score(right, 3);
  lesson.event('checked', { right });
  keep();
});

document.getElementById('finish').addEventListener('click', () => {
  lesson.complete();
  result.textContent = 'Finished. Well done.';
});

// Put back what this student saved last time (null the first time).
lesson.load().then((saved) => {
  if (!saved) return;
  for (const [name, value] of Object.entries(saved.answers || {})) {
    if (quiz.elements[name]) quiz.elements[name].value = value;
  }
  slider.value = saved.explored || 0;
}).catch(() => {});
</script>
</body>
</html>
`
