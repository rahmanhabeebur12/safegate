import pytest

from app.db import connect, create_schema
from app.seed import seed
from app.tools.mock_office import MockOffice


@pytest.fixture
def conn(tmp_path):
    connection = connect(tmp_path / "test.db")
    create_schema(connection)
    seed(connection)
    yield connection
    connection.close()


@pytest.fixture
def office(conn):
    return MockOffice(conn)
