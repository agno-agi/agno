from unittest.mock import Mock

from agno.utils import log as log_module
from agno.utils.log import configure_agno_logging


def test_configure_agno_logging_sets_global_logger():
    """Test that configure_agno_logging can set the global logger."""
    mock_logger = Mock()
    original_logger = log_module.logger

    try:
        # Configure Agno to use the custom logger and assert it works
        configure_agno_logging(custom_default_logger=mock_logger)
        assert log_module.logger is mock_logger

        # Import our general log_info, call it and assert it used our custom logger
        from agno.utils.log import log_info

        log_info("Test message")

        mock_logger.info.assert_called_once_with("Test message")

    finally:
        log_module.logger = original_logger


def test_configure_agno_logging_sets_specialized_loggers():
    """Test that configure_agno_logging can set agent_logger, team_logger, and workflow_logger."""
    mock_agent_logger = Mock()
    mock_team_logger = Mock()
    mock_workflow_logger = Mock()

    original_agent_logger = log_module.agent_logger
    original_team_logger = log_module.team_logger
    original_workflow_logger = log_module.workflow_logger

    try:
        configure_agno_logging(
            custom_agent_logger=mock_agent_logger,
            custom_team_logger=mock_team_logger,
            custom_workflow_logger=mock_workflow_logger,
        )
        assert log_module.agent_logger is mock_agent_logger
        assert log_module.team_logger is mock_team_logger
        assert log_module.workflow_logger is mock_workflow_logger

    finally:
        log_module.agent_logger = original_agent_logger
        log_module.team_logger = original_team_logger
        log_module.workflow_logger = original_workflow_logger


def test_agno_logger_forwards_positional_format_args():
    import logging

    class _ListHandler(logging.Handler):
        def __init__(self):
            super().__init__()
            self.messages = []

        def emit(self, record):
            self.messages.append(record.getMessage())

    logger = log_module.AgnoLogger("test-agno-format", level=logging.DEBUG)
    handler = _ListHandler()
    logger.addHandler(handler)
    logger.info("hello %s", "world")
    logger.debug("n=%d", 1)

    assert handler.messages == ["hello world", "n=1"]


def test_log_info_and_log_debug_forward_format_args_and_preserve_center_kw():
    import logging

    class _ListHandler(logging.Handler):
        def __init__(self):
            super().__init__()
            self.messages = []

        def emit(self, record):
            self.messages.append(record.getMessage())

    from unittest.mock import patch

    test_logger = log_module.AgnoLogger("test-module-format", level=logging.DEBUG)
    handler = _ListHandler()
    test_logger.addHandler(handler)
    original_logger = log_module.logger
    original_debug_on = log_module.debug_on
    try:
        log_module.logger = test_logger
        log_module.debug_on = True
        log_module.log_info("hello %s", "world")
        log_module.log_debug("n=%d", 1)
        with patch("agno.utils.log.center_header", return_value="=== title ===") as mock_center:
            log_module.log_info("title", center=True, symbol="=")

        mock_center.assert_called_once_with("title", "=")
        assert handler.messages == ["hello world", "n=1", "=== title ==="]
    finally:
        log_module.logger = original_logger
        log_module.debug_on = original_debug_on
