# Shipping project

Run the calculation from the repository root with Python. No provider account or database is needed.

```bash
python cookbook/06_coding_agents/data/sample_project/shipping.py
```

[shipping.py](shipping.py) reads [orders.json](orders.json) from this directory. The $40 order costs $8 to ship. The $100 and $125 orders both ship free. Importing the module exposes `shipping_fee` without reading the orders.

The [quickstart](../../00_quickstart/) asks Claude or Codex to explain these results. Examples that edit the project work on temporary copies.
