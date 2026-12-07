import os

import pytest

from tests.helpers import LineSocket, raw


@pytest.fixture(autouse=True, scope="session")
def _private_log_folder(tmp_path_factory):
    """Commands under test (e.g. `apex run`) write log files: keep them out of the user's log folder."""
    old = os.environ.get("APEX_LOG_DIR")
    os.environ["APEX_LOG_DIR"] = str(tmp_path_factory.mktemp("logs"))
    yield
    if old is None:
        os.environ.pop("APEX_LOG_DIR", None)
    else:
        os.environ["APEX_LOG_DIR"] = old


@pytest.fixture
def make_raw():
    return raw


@pytest.fixture
def connect():
    opened = []

    def _connect(address):
        c = LineSocket(address)
        opened.append(c)
        return c

    yield _connect
    for c in opened:
        c.close()
