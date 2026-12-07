# Glossary

engtest is a command-line runner for Python tests written as functions.

## Language

Test File:
A Python file whose name matches `test_*.py` and that engtest can search for
Test Functions.

Test Function:
A synchronous, non-generator Python function defined in a Test File under a
name beginning with `test_`.

Parameter Row:
One set of positional arguments for a Test Function.

Target:
An optional command-line selection written as a directory path, a Test File
path, or a Test File path followed by `::` and a pattern for Test Function
names in that file.
Relative paths are resolved from the working directory.

Discovery:
The process of finding Test Files, loading them, and collecting Test Functions
that match the Target, if supplied. Each valid Parameter Row produces its own
Test Case.

Discovery Error:
A problem encountered during Discovery, such as an invalid Target, a Test File
that fails to import, an invalid Parameter Row, or an unsupported async or
generator function.

Test Case:
A single invocation of a Test Function with a Test ID and, when parameterized,
one Parameter Row.

Test ID:
The identifier for a Test Case, written as `path::function` or
`path::function[index]` for a Parameter Row. The path is relative to the
working directory for files inside it and absolute otherwise.

Seed:
The integer that determines the execution order of the collected Test Cases.
The same Seed reproduces the order for the same set of Test IDs and Python
version.

Test Result:
The outcome of running a Test Case, including its Test ID and duration. A
failed Test Result also includes a traceback.

Run Diagnostics:
The structured record of a run, including its Seed, Target, execution order,
captured output, and detailed failure traces.
