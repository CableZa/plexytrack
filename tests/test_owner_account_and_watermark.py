"""Tests for owner-history account resolution and the incremental-sync watermark.

Covers plex_utils.resolve_local_account_id (username -> server-local id, with a
fallback to the owner) and app._run_start_watermark (run-start timestamp used as
the next incremental window's floor). No network or Plex access.
"""

import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import plex_utils as pu
import app


def _server(accounts):
    return SimpleNamespace(systemAccounts=lambda: accounts)


def test_resolve_matches_username_to_local_id():
    server = _server([
        SimpleNamespace(id=1, name="Owner"),
        SimpleNamespace(id=42, name="Kid"),
    ])
    # Case-insensitive match on the connecting account's username.
    assert pu.resolve_local_account_id(server, SimpleNamespace(username="owner")) == 1
    assert pu.resolve_local_account_id(server, SimpleNamespace(username="Kid")) == 42


def test_resolve_falls_back_to_owner_when_no_match():
    server = _server([SimpleNamespace(id=1, name="Owner")])
    assert pu.resolve_local_account_id(server, SimpleNamespace(username="ghost")) == 1


def test_resolve_falls_back_to_owner_when_systemaccounts_unavailable():
    def boom():
        raise RuntimeError("systemAccounts not permitted for this token")

    server = SimpleNamespace(systemAccounts=boom)
    assert pu.resolve_local_account_id(server, SimpleNamespace(username="owner")) == 1


def test_watermark_uses_run_start_and_normalises_to_z():
    previous = app.SYNC_STATE.get("started_at")
    try:
        app.SYNC_STATE["started_at"] = "2026-08-09T14:30:00.123456+00:00"
        assert app._run_start_watermark() == "2026-08-09T14:30:00.123456Z"
    finally:
        app.SYNC_STATE["started_at"] = previous


def test_watermark_falls_back_to_parseable_now():
    from datetime import datetime

    previous = app.SYNC_STATE.get("started_at")
    try:
        app.SYNC_STATE["started_at"] = None
        stamp = app._run_start_watermark()
        assert stamp.endswith("Z")
        # Parseable by the same logic that consumes lastSync elsewhere.
        datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    finally:
        app.SYNC_STATE["started_at"] = previous
