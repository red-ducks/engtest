---
title: Count lines
---

Run `engtest lines` in a project to see totals, top-level directories and the
ten largest files. The `.` row groups files in the working directory. Rows sort
by physical lines, largest first, then by path.

```sh
engtest lines src/engtest
engtest lines tests
engtest lines README.md
```

Pass a directory to list every matching file recursively, or a file to inspect
it alone. Test files use the same counts as other Python files. Engtest never
imports or runs the files.

Each physical line counts once, including a final line without a newline.

- **Blank** includes whitespace-only lines in either format, even inside strings.
- **Comments** includes Python comment-only lines and nonblank module, class
  and function docstring lines.
- **Code** includes other Python lines. Code wins on a line shared with a
  comment or docstring.
- **Docs** includes all nonblank Markdown lines, including fenced examples.

Engtest uses Git to include tracked and nonignored untracked `.py` and `.md`
files. It skips symlinks. Outside a worktree it warns and scans without Git
exclusions. Python uses its declared encoding and Markdown uses UTF-8.

An invalid or unsupported file argument exits 2. Unreadable files, decoding
errors and Python parse errors also exit 2. Check stderr for omitted paths.
The report still includes valid files.
