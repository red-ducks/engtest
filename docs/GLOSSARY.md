---
title: Glossary
navbar:
  text: Glossary
  after: Developer Guide
---

## Tests and inputs

| Term | Meaning |
| --- | --- |
| **Test File** | A Python file matching `test_*.py`. |
| **Test Function** | A synchronous, non-generator function defined in a Test File under a module-level name starting with `test_`. |
| **Test Case** | One collected call to a Test Function. |
| **Patch** | A temporary change to a value or callable that Engtest restores when the current Test Case ends. |
| **Output View** | Python text written to standard output and standard error since a Test Case started or cleared that view. |
| **Parameter Row** | One set of positional arguments for a Test Case. |
| **Test Data** | Files used as inputs or expected outputs. Local files belong to one test directory. Shared files belong to its enclosing tests tree. |
| **Data Case** | A directory of related Test Data supplied as one Parameter Row. |
| **Test ID** | The identifier for one Test Case, such as `test_math.py::test_add[0]`. Paths outside the working directory are absolute. |

## Selection and order

| Term | Meaning |
| --- | --- |
| **Target** | A directory, Test File, or Test File with a function pattern and optional row label. Relative paths start at the working directory. |
| **Named Suite** | A project-defined grouping of Test Files identified by one or more directories. |
| **Default Suites** | The Named Suites selected when the command leaves the run scope implicit. |
| **Discovery** | Finding and loading Test Files and collecting Test Cases within the requested scope. |
| **Discovery Error** | A collection problem such as a failed import, invalid Target or invalid Parameter Row. |
| **Full Run Baseline** | Evidence from a full suite with passing tests and complete coverage observations, tied to project files and the execution environment. |
| **Default Suites Baseline** | Evidence from passing Test Cases in the Default Suites, tied to their dependencies and execution environment. |
| **Affected Test Case** | A Test Case whose Test File changed or whose observed dependencies include a changed file. |
| **Seed** | An integer that determines shuffled dispatch and report order for the same Test IDs and Python version. |

## Results and coverage

| Term | Meaning |
| --- | --- |
| **Test Result** | A Test Case outcome with its ID, duration and, on failure, traceback. |
| **Command Result** | The exit code, standard output and standard error of one command run by a Test Case. |
| **Total Test Time** | The sum of all Test Case durations in one run. Cases running in parallel can make this longer than the elapsed time. |
| **Structural Diff** | Differences by dictionary key, list index or set member in a failed equality assertion. |
| **Run Diagnostics** | Saved details of selection, order, settings, results, output and traces. |
| **Coverage Snapshot** | Combined observations from Discovery and the latest valid execution of each Test ID in a project or suite scope. |
| **Branch Exit** | One possible transition from a line with multiple destinations, including a possible function exit. |
| **Observed Arc** | A recorded line transition, including entry to or exit from a code object. |

## Linting

| Term | Meaning |
| --- | --- |
| **Lint Rule** | An annotated function that asserts properties of a source object. |
| **Default Lint Rule** | A Lint Rule that Engtest supplies and runs automatically during linting unless the project disables it. |
| **Block** | Consecutive statements in a function's immediate body, separated from other groups by blank lines. |
| **Lint Violation** | A failed assertion when applying a Lint Rule to a source object. |
