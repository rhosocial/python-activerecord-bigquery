# tests/rhosocial/activerecord_bigquery_test/feature/basic/bulk_crud/test_batch_limits_chunking.py
"""Bulk batches honour the parameter ceiling the dialect declares.

These run against the emulator because the chunk boundary is only observable
through the backend calls a real ``bulk_create`` / ``bulk_delete`` makes. The
dialect's answer is stubbed to a small cap so a handful of rows crosses it.
"""

from rhosocial.activerecord.backend.options import BulkInsertOptions
from rhosocial.activerecord.backend.suggestion import BatchLimitsSuggestion


def _stub_limits(monkeypatch, model, limits):
    monkeypatch.setattr(
        type(model.backend().dialect),
        "suggest_batch_limits",
        lambda self, request: limits,
    )


class TestBulkCreateChunking:
    def test_rows_are_chunked_at_the_parameter_limit(self, bulk_user_class, monkeypatch):
        """Three columns per row and a six-parameter cap make two-row batches."""
        # The generated id is not sent, so each row contributes three values.
        _stub_limits(monkeypatch, bulk_user_class, BatchLimitsSuggestion(max_parameters=6))

        backend = bulk_user_class.backend()
        calls = []
        original = backend.bulk_insert

        def spying(options):
            calls.append(options)
            return original(options)

        monkeypatch.setattr(backend, "bulk_insert", spying)

        records = [
            bulk_user_class(name=f"row-{i}", age=i, email=f"row-{i}@test.com") for i in range(3)
        ]
        bulk_user_class.bulk_create(records)

        assert [len(options.columns) for options in calls] == [3, 3]
        assert [len(options.rows) for options in calls] == [2, 1]
        assert [record.id for record in records] == [1, 2, 3]


class TestBulkDeleteChunking:
    def test_chunks_keep_one_snapshot_per_record(self, bulk_user_class, monkeypatch):
        """Two rows per DELETE still produce a complete snapshot for each row."""
        records = [
            bulk_user_class(id=i + 1, name=f"row-{i}", age=i, email=f"row-{i}@test.com")
            for i in range(3)
        ]
        backend = bulk_user_class.backend()
        # Seed in one statement so the test's own cost stays within budget;
        # this is setup, not the operation under test.
        backend.bulk_insert(
            BulkInsertOptions(
                table=bulk_user_class.table_name(),
                schema_name=bulk_user_class.schema_name(),
                columns=["id", "name", "age", "email"],
                rows=[[record.id, record.name, record.age, record.email] for record in records],
                primary_key="id",
            )
        )
        for record in records:
            record._is_from_db = True
            record.reset_tracking()

        _stub_limits(monkeypatch, bulk_user_class, BatchLimitsSuggestion(max_parameters=2))
        calls = []
        original = backend.delete

        def spying(options):
            calls.append(len(options.where.values.value))
            return original(options)

        monkeypatch.setattr(backend, "delete", spying)

        affected = bulk_user_class.bulk_delete(records, keep_snapshot=True)

        # One primary-key parameter per row, two parameters per statement.
        assert calls == [2, 1]
        assert affected == 3
        assert all(record.deleted_snapshot is not None for record in records)
        assert [record.deleted_snapshot.primary_key["id"] for record in records] == [1, 2, 3]
        assert [record.deleted_snapshot.fields["name"] for record in records] == [
            "row-0",
            "row-1",
            "row-2",
        ]
