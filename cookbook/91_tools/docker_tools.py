"""Count Docker containers by state without exposing their names, labels or ports."""

import json
from argparse import ArgumentParser
from collections import Counter
from contextlib import closing

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true", help="Include stopped containers")
    args = parser.parse_args()

    from agno.tools.docker import DockerTools

    inventory = DockerTools(include_tools=["list_containers"])
    if not hasattr(inventory, "client"):
        raise RuntimeError("Could not connect to Docker. Check the daemon and socket.")
    with closing(inventory.client):
        result = inventory.list_containers(all=args.all)
    if result.startswith("Error"):
        raise RuntimeError("Could not list containers. Check Docker access.")
    containers = json.loads(result)
    print("Containers:", len(containers))
    for status, count in Counter(item["status"] for item in containers).items():
        print(status, count)
