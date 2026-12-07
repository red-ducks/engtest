---
title: Glossary
navbar:
  text: Glossary
  after: Developer Guide
---

**Test File**. A Python file matching `test_*.py`.

**Test Function**. A synchronous, non-generator function defined in a Test
File under a name starting with `test_`.

**Parameter Row**. One set of positional arguments for a Test Function.

**Target**. An optional CLI selection. It accepts a directory, Test File, or
Test File with a `::` function pattern. Relative paths start at the working
directory.

**Discovery**. Finding and loading Test Files, then collecting the Test
Functions and valid Parameter Rows that match the Target.

**Discovery Error**. A problem during Discovery, such as a failed import,
invalid Target or Parameter Row, or unsupported function type.

**Test Case**. One invocation of a Test Function, with one Parameter Row if
parameterized.

**Test ID**. A Test Case identifier, written as `path::function` or
`path::function[index]`. Paths outside the working directory are absolute.

**Seed**. An integer that reproduces execution order for the same Test IDs
and Python version.

**Test Result**. A Test Case outcome, including its ID and duration. Failures
also include a traceback.

**Run Diagnostics**. A structured record of the Target, Seed, execution order,
captured output, and failure traces.
