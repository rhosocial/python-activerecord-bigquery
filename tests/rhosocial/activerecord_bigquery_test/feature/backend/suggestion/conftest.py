# tests/rhosocial/activerecord_bigquery_test/feature/backend/suggestion/conftest.py
"""Environment for the shared backend-suggestion contracts, without a server.

A suggestion is a pure value: it reads the dialect's declarations and returns
a frozen answer. The shared contracts ask their questions of a dialect, so an
unconnected ``BigQueryBackend`` is enough here -- the adapter table is built in
``__init__`` and the dialect answers every suggestion directly. Each contract's
own fixture name is aliased onto that one dialect below.
"""

import pytest

from rhosocial.activerecord.backend.impl.bigquery.backend.backend import (
    BigQueryBackend,
)


@pytest.fixture
def database():
    """An unconnected backend: its dialect and adapter registry are complete."""
    return BigQueryBackend(project="demo", dataset="demo")


@pytest.fixture
def dialect(database):
    return database.dialect


@pytest.fixture
def ddl_dialect(dialect):
    return dialect


@pytest.fixture
def data_adapters_backend(database):
    return database


@pytest.fixture
def column_types_dialect(dialect):
    return dialect


@pytest.fixture
def functions_dialect(dialect):
    return dialect


@pytest.fixture
def generated_key_dialect(dialect):
    return dialect


@pytest.fixture
def string_concatenation_dialect(dialect):
    return dialect


@pytest.fixture
def batch_limits_dialect(dialect):
    return dialect


@pytest.fixture
def index_type_dialect(dialect):
    return dialect


@pytest.fixture
def isolation_levels_dialect(dialect):
    return dialect


@pytest.fixture
def table_options_dialect(dialect):
    return dialect


@pytest.fixture
def change_point_dialect(dialect):
    return dialect
