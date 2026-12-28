# Select a route

These examples use local data and need no model key.

Run from the repository root in an activated environment with Agno and SQLAlchemy installed. Each run uses temporary SQLite storage.

## [router_user_selection.py](router_user_selection.py)

Choose `total` for 23 tickets or `peak` for 8. Add `--stream` to watch the pause event before the script loads the saved run.

```bash
python cookbook/04_workflows/08_human_in_the_loop/router/router_user_selection.py
```

## [router_multi_selection.py](router_multi_selection.py)

Enter `upper,prefix` and then try `prefix,upper` in a new run. The second order capitalizes the prefix too. Each edit can appear once.

```bash
python cookbook/04_workflows/08_human_in_the_loop/router/router_multi_selection.py
```

## [router_nested_choices.py](router_nested_choices.py)

Choose `title` to run a single step or `listing` for a group that also adds the time and place. The full listing should include Saturday at 10 am in the reading room.

```bash
python cookbook/04_workflows/08_human_in_the_loop/router/router_nested_choices.py
```

## [router_confirmation.py](router_confirmation.py)

Enter `y` to route an invoice question to Billing. Press Enter to cancel before routing.

```bash
python cookbook/04_workflows/08_human_in_the_loop/router/router_confirmation.py
```

## [router_output_review.py](router_output_review.py)

Enter `a` to approve the first draft, `r` to choose again or press Enter to cancel. Try `r`, `detailed`, then `a` to include the closing time. A third request to reroute cancels the review.

```bash
python cookbook/04_workflows/08_human_in_the_loop/router/router_output_review.py
```
