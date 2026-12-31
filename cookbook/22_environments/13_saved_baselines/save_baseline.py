"""Save the results of two attempts per task for a later comparison."""

from pathlib import Path
from tempfile import mkdtemp

from agno.environments import run_rollouts

if __name__ == "__main__":
    if __package__:
        from ._packing import packing_environment
    else:
        from _packing import packing_environment

    result = run_rollouts(packing_environment(), k=2)
    print(result)
    path = Path(mkdtemp(prefix="agno-baseline-")) / "baseline.json"
    result.save(path)
    print("Saved baseline:", path)
