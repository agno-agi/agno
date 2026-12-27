"""Save informational messages to a file and show warnings on the console."""

import logging
from pathlib import Path

from agno.utils.log import configure_agno_logging, log_info, log_warning

if __name__ == "__main__":
    path = Path("tmp/agent.log")
    path.parent.mkdir(exist_ok=True)
    logger = logging.getLogger("service")
    logger.setLevel(logging.INFO)
    logger.propagate = False

    file = logging.FileHandler(path, encoding="utf-8")
    file.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    logger.addHandler(file)

    console = logging.StreamHandler()
    console.setLevel(logging.WARNING)
    console.setFormatter(logging.Formatter("%(name)s %(levelname)s %(message)s"))
    logger.addHandler(console)

    configure_agno_logging(custom_default_logger=logger, custom_agent_logger=logger)
    log_info("Logging configured")
    log_warning("No tickets found")
    print("Read both messages in", path)
