# Plan 2 verification: real Word teacher's copies

## Real sample files

`samples/` was empty when the Word reader (Task 5) was finished, so `read_docx` has not yet run
on a real teacher's copy. Its 13 rules are tested only on files built in code
(`backend/tests/docx_fixtures.py`), and Word itself was never used to make them. Until real files
are read, the reader is **untested on real teacher files**.

**Teacher:** put one or two real teacher's copies (highlighted answers, as used in class) in
`samples/`. The check is then, per file:

- run `read_docx` over it and list its sections, blanks (with answers) and warnings;
- open the file in Word beside that list, and note anything misread: a highlighted phrase
  split into two blanks, a missing or extra section, a code listing read as prose, a lost list
  or table, a picture or equation that was dropped;
- fix each miss in the reader, with a test built from that case.

Likely spots to look at first:
- highlights inside hyperlinks, text boxes and tables;
- answers with `/`;
- headings that are bold paragraphs, not Word heading styles;
- pictures pasted as EMF or WMF (old diagrams and Equation Editor objects).
