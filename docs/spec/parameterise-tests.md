# Parameterised tests

## Problem Statement

Test authors who want to check the same behavior against several inputs have to repeat the assertions or write their own loop and failure reporting.

## Solution

Provide a standalone `parameterise` decorator that takes a list of inputs, a list of expected outputs, and a shared description. Calling the decorated test runs its assertions once for each input and expected output pair.

## User Stories

1. As a test author, I want to supply inputs and expected outputs in two lists, so that I can reuse one test body across cases.
2. As a test author, I want the lists paired in order, so that I can tell which expected output belongs to each input.
3. As a test author, I want to pass values such as `None`, tuples, or dictionaries as individual inputs, so that the test body receives each value as supplied.
4. As a test author, I want to write the assertions in the test body, so that each case can check the behavior appropriate to the test.
5. As a test author, I want invalid declarations rejected up front, so that a typo or empty list cannot silently omit a case.
6. As a test author, I want a required description and a position for each failing case, so that I can find the pair that failed.
7. As a test author, I want the remaining cases to run after a failure, so that I can diagnose multiple failures in one invocation.

## Implementation Decisions

- Export `parameterise` from the top-level package. It takes `inputs`, `expected_outputs`, and `description`.
- Require non-empty lists of equal length and a description containing non-whitespace text. Capture the pairs when the decorator is created.
- The decorated test is a callable taking zero arguments. It passes each pair to the original function as two positional arguments in list order.
- After all cases run, raise an `ExceptionGroup` if any case raised an exception. The group includes the shared description and each failure includes its one-based case position. Interpreter-level interrupts propagate immediately.

## Testing Decisions

- Exercise the public decorator by calling decorated functions. Check ordered pairing, invalid declarations, and failure reporting with later cases still running.
- The repository has no prior behavioral test suite. Use the standard library for verification.

## Out of Scope

Test discovery, runner integration, asynchronous test functions, and automatic output comparison.
