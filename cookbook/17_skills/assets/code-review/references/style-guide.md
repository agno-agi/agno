# Python review guide

Check the result before polishing the code. For a cart total, trace one line
with multiple units, then try an empty cart. A test with only one unit can
miss a quantity bug.

## Naming and layout

- Use `snake_case` for variables and functions, `PascalCase` for classes and
  `UPPER_SNAKE_CASE` for constants.
- Prefer `order_total` to `orderTotal` or `t`. Use short counters such as `i`
  only when the meaning is clear.
- Iterate over the items directly when you do not need an index.
- Keep lines at or below 100 characters and remove trailing whitespace.

## Behavior and tests

- Preserve the public function signature unless the caller asks to change it.
- State any assumptions about missing fields, invalid quantities or prices.
- Show a small test with a concrete expected result. Identify it as a proposed
  test unless it was run.

The bundled checker parses Python and reports a few naming and whitespace
issues. A clean report says nothing about the correctness of a calculation.
