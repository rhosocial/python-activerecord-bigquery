# backend rule wrapper: validation must use real expressions, never monkeypatch.
from rhosocial.activerecord.testsuite.feature.rules.contracts.monkeypatch import *  # noqa: F401,F403,E501