import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import db  # noqa: E402
from app import create_app  # noqa: E402


@pytest.fixture
def conn(tmp_path):
    c = db.connect(str(tmp_path / "test.db"))
    db.reset(c)
    yield c
    c.close()


@pytest.fixture
def client(tmp_path):
    app = create_app(str(tmp_path / "api.db"))
    return app.test_client()
