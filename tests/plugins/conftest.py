"""The session's real installs of scratch plugins (``install_support``), made once, when a test first asks."""
from __future__ import annotations

import pytest

from .install_support import EDITABLE_QUERIES, QUERIES, Installs


@pytest.fixture(scope='session')
def installs(tmp_path_factory) -> Installs:
    return Installs(tmp_path_factory.mktemp('plugin-installs'))


@pytest.fixture(scope='session')
def resolved(installs) -> dict[str, dict]:
    """The resolver's documents of every plugin of the wheels' environment, by ``"<distribution> <group> <name>"``."""
    return installs.resolve(installs.wheels_env, QUERIES)


@pytest.fixture(scope='session')
def resolved_editable(installs) -> dict[str, dict]:
    """The same of the editable environment."""
    return installs.resolve(installs.editable_env, EDITABLE_QUERIES)
