---
title: Build the documentation
---

Install [Quarto](https://quarto.org/docs/get-started/) 1.9.18 or newer and
make sure `quarto --version` works. Run the build and preview commands from
the repository root.

```sh
uv run --locked --group docs great-docs build
uv run --locked --group docs great-docs preview
```

The build writes HTML to `docs/_site/`. The preview command serves the
site locally and prints its URL.

Add one task per Markdown page in the relevant guide and update its
`README.md`. The numbered filenames set the page order. Link to the Markdown
source so links work on GitHub and in the compiled site. Aim for a
page readers can finish in under a minute.

[Start of the user guide](../user/01-quickstart.md)
