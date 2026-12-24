# Commit types

Choose the type that best describes the main change. A regression test that
ships with a bug fix usually belongs in the same `fix` commit.

| Type | Use for | Example |
| --- | --- | --- |
| `feat` | A new capability | `feat(cart): support discount codes` |
| `fix` | A behavior change that corrects a defect | `fix(cart): include item quantities in totals` |
| `docs` | Documentation | `docs: explain the cart examples` |
| `style` | Formatting | `style: format checkout helpers` |
| `refactor` | Restructuring that preserves behavior | `refactor(cart): extract subtotal calculation` |
| `perf` | Performance improvements | `perf(cart): batch product lookups` |
| `test` | Test changes | `test(cart): cover empty orders` |
| `chore` | Maintenance | `chore: refresh development tools` |
| `build` | Packaging or build changes | `build: include sample files in the wheel` |
| `ci` | Continuous integration | `ci: check cookbook links` |
| `revert` | Undoing an earlier commit | `revert: restore previous cart calculation` |

Aim for a subject of 72 characters or fewer. Add `!` before the separator for
a breaking change, as in `feat(cart)!: require an explicit currency`. The
validator checks the subject line only.
