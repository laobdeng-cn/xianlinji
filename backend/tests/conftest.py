import uuid

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.pool import StaticPool

from app.db.base import Base


@pytest.fixture
def sqlite_engine():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def register_functions(connection, _record):
        connection.create_function("gen_random_uuid", 0, lambda: uuid.uuid4().hex)
        connection.create_function("char_length", 1, lambda value: None if value is None else len(value))

    try:
        Base.metadata.create_all(engine)
        yield engine
    finally:
        engine.dispose()
