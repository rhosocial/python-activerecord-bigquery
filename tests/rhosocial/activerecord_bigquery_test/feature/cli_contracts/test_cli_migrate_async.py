# tests/rhosocial/activerecord_bigquery_test/feature/cli_contracts/test_cli_migrate_async.py
"""Bridge to the shared ``feature/cli`` migrate contract."""

from rhosocial.activerecord.testsuite.feature.cli.test_cli_migrate_async import *  # noqa: F401,F403

from support.rich_env import no_rich

#: The shared contract reads the CLI's own output, so its content is judged
#: here; the rich run only smokes the rendering, in ``test_cli_rich_smoke.py``.
pytestmark = no_rich
