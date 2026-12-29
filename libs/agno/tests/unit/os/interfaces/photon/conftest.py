"""Fixtures for the Photon AgentOS interface tests. Photon's SDK needs Python 3.11 and the photon extra."""

try:
    from tests.unit.tools.photon.support import clean_environment, client, make_client, photon  # noqa: F401
except ImportError:
    # Without the extra, or below Python 3.11, each test module here skips itself with importorskip. A skip
    # raised in a conftest would abort pytest when this folder is passed on the command line.
    pass
