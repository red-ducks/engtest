---
title: Build the documentation
---

Install [Quarto](https://quarto.org/docs/get-started/) and check
`quarto --version`. Use 1.11.9 to match the Pages workflow.

## Build and preview

From the repository root, build the site, then start the local preview.

```sh
uv run --locked --group docs great-docs build
uv run --locked --group docs great-docs preview
```

Find the HTML in `docs/_site/`. Open the URL printed by the preview command.

## Add a page

1. Give one task its own numbered Markdown file. Numbers set the order.
   Put user features in `docs/user/02-features/`.
2. Lead with the action and expected result. Aim for under a minute to read.
3. Update the guide's `README.md`. Link to Markdown files so links work on
   GitHub and in the site. Check both destinations after building.

[Start of the user guide](../user/01-quickstart.md)
