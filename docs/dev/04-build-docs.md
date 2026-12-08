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

Give each task its own Markdown page and update the guide's `README.md`.
Numbered filenames set the page order. Link to the Markdown source so links
work on GitHub and in the compiled site. Aim for under a minute per page.
Add new user-facing features under `docs/user/02-features/`.

[Start of the user guide](../user/01-quickstart.md)
