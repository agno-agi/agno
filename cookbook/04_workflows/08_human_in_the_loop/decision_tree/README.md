# Make consecutive decisions

Each answer affects the result handed to the next step. Both examples run without a model key.

Run from the repository root in an activated environment with Agno and SQLAlchemy installed. Each run uses temporary SQLite storage.

## [decision_tree.py](decision_tree.py)

Choose how to report three days of loans. Enter `y` twice for a public bulletin with 30 loans and a peak of 12. Press Enter twice to see the total alone in staff notes.

```bash
python cookbook/04_workflows/08_human_in_the_loop/decision_tree/decision_tree.py
```

## [multi_component_decision_tree.py](multi_component_decision_tree.py)

Start with water and a map. Choose whether to add snacks, run the numbering loop and print each item on its own line. Compare three approvals with three blank answers.

```bash
python cookbook/04_workflows/08_human_in_the_loop/decision_tree/multi_component_decision_tree.py
```
