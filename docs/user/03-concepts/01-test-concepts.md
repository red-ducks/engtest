---
title: Test concepts
---

During **Discovery**, Engtest finds **Test Files** that match `test_*.py` and
collects the **Test Functions** defined in them. A **Target** narrows that
selection to a directory, a file, a function pattern, or a specific row.

A **Test Function** is the Python function you write. A **Test Case** is one
collected call to that function. A function with no parameterization yields
one case. A function with three valid **Parameter Rows** yields three cases
when all three rows are selected. Each case has its own inputs.

The **Test ID** identifies a case in the report and can select it on the
command line. For example, `tests/test_math.py::test_add[0]` identifies
the first numbered row of `test_add` in that file. Rows collected from files
or directories use path labels, such as `test_parser[basic.json]`.
Shuffling changes the order of those cases while their IDs stay the same.

[Glossary](../../GLOSSARY.md) ·
[Select tests](../02-features/01-select-tests.md)
