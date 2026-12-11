---
title: Test concepts
---

A **test function** is what you write. A **test case** is one call that
Engtest collects. Three valid parameter rows give one function three cases.

## Read a test ID

In `tests/test_math.py::test_add[0]` each part identifies what to run.

| Part | Meaning |
| --- | --- |
| `tests/test_math.py` | Test file |
| `::test_add` | Function defined in that file |
| `[0]` | First explicit parameter row |

File and directory rows use labels such as `[basic.json]`. A function
without rows has one case and no bracketed label. Shuffling preserves IDs.

During **discovery**, Engtest finds `test_*.py` files and collects their
`test_*` functions. Supply a test ID as a **target** to run just that case.

[Glossary](../../GLOSSARY.md) · [Select tests](../02-features/01-select-tests.md)
