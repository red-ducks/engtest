# Initial runner

## Problem Statement

The main branch packages engtest but has no command for running tests. The
reference runner supports the needed workflow, but its discovery code makes
readers follow several filters and track two pieces of state while finding a
test module's import name.

## Solution

Ship a standalone `engtest` command that runs ordinary Python test functions
and reports what happened. Preserve the reference runner's CLI behavior and
make file selection, function collection, and package imports read in the
order they happen.

## User Stories

1. As a developer, I want to run all tests from the project root so I can
   check the whole project with one command.
2. As a developer, I want to pass a file or a `FILE::FUNCTION` target so I
   can focus on a failure without importing unrelated test files.
3. As a developer, I want recursive discovery to skip hidden directories,
   virtual environments, bytecode caches, and directory symlinks so the run
   stays focused on the project's tests.
4. As a developer, I want test files inside packages to use Python imports
   so they can share helpers.
5. As a developer, I want standalone test files with the same basename to
   produce distinct test IDs so I can tell their results apart.
6. As a developer, I want only locally defined test functions to be
   collected so imported functions and class methods stay out of the run.
7. As a developer, I want async and generator test functions reported as
   discovery errors so their unexecuted bodies cannot appear to pass.
8. As a developer, I want an import error to include its traceback and allow
   tests from other files to run so I can diagnose problems in one pass.
9. As a developer, I want the reported seed to reproduce the run order so I
   can debug order-dependent failures.
10. As a developer, I want test IDs, durations, and failure tracebacks so I
    can find and diagnose individual failures.
11. As a CI maintainer, I want distinct exit codes for success, test
    failures, discovery or usage errors, and empty selections so I can
    interpret the outcome.
12. As a maintainer, I want the discovery flow to read in execution order
    so I can change it without tracing unrelated branches.

## Implementation Decisions

- Discover case-sensitive `test_*.py` files from the current directory in
  deterministic traversal order. Resolve explicit targets from the same
  directory and use relative test IDs for paths inside it.
- Use a direct lookup for a named function. Apply the same eligibility
  checks to those candidates and to the members of a fully selected module.
- Find a package test's import root and derive its dotted name from the
  relative path. Use path-derived module names for standalone files and
  report imports that resolve to a different package file.
- Call synchronous test functions without arguments. Shuffle with a local
  seeded random generator, measure duration, and capture exceptions for the
  report. Reject optimized Python because it disables assertions.
- Use exit codes 0 for success, 1 for test failures, 2 for discovery or
  usage errors, and 5 for an empty selection. Discovery errors take
  precedence when a run also has test failures.
- Support Python 3.11 and newer with the standard library.

## Testing Decisions

- Exercise the installed command from temporary projects and assert on
  output and exit codes using the reference branch's independent
  `unittest` suite.
- Run the reference branch's direct discovery and execution tests with
  engtest. Check which functions are collected, which errors are recorded,
  and whether the seed reproduces execution order.
- Run both suites with the existing Python version matrix.

## Out of Scope

- Fixtures, parametrization, class-based tests, and async execution.
- Changes to the reference branch or repository workflow policy.
