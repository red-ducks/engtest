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

**Test Data**. File-based inputs and expected outputs used by a Test Case.
Local Test Data belongs to a Test File's directory. Shared Test Data belongs
to its tests tree.

**Data Case**. A directory of related Test Data used together as a
Parameter Row.

**Target**. An optional CLI selection. It accepts a directory, Test File, or
Test File with a `::` function pattern and optional row label. Relative paths
start at the working directory.

**Discovery**. Finding and loading Test Files, then collecting Test Cases.
A Target can narrow which functions are collected.

**Discovery Error**. A problem during Discovery, such as a failed import,
invalid Target or Parameter Row, or unsupported function type.

**Test Case**. One collected call to a Test Function, with one Parameter Row
if parameterized.

**Test ID**. A Test Case identifier, written as `path::function` or
`path::function[label]`. Paths inside the working directory are relative to
it. Other paths are absolute.

**Seed**. An integer used to shuffle Test Cases. Reusing it with the same
Test IDs and Python version reproduces their dispatch and report order.

**Test Result**. A Test Case outcome, including its ID and duration. Failures
also include a traceback.

**Structural Diff**. A failure detail that identifies changes by dictionary
key, list index, or set member in a collection equality assertion.

**Run Diagnostics**. A structured record of the Target, optional Seed,
worker setting, Test Case order, captured output, and failure traces.

**Branch Exit**. A possible transition from a source line that can continue
in more than one direction. The destination can be the end of a function.

**Observed Arc**. A source line transition seen during execution, including
entry to or exit from a code object.

**Full Run Baseline**. Evidence from a successful run of every Test Case in
the working directory, tied to the project files and execution environment.

**Affected Test Case**. A Test Case with an observed dependency on a changed
file or whose own Test File changed.

**Lint Rule**. An annotated Python function that asserts properties of a
source object.

**Block**. A group of consecutive statements in the immediate body of a
function, separated from adjacent groups by blank lines.

**Lint Violation**. A failed assertion from applying a Lint Rule to a source
object.
