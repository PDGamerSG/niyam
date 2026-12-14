"""Restore the selected Bolt endpoint only for explicitly requested graph tests."""

import os

import pytest

from niyam.config import get_settings

_LIVE_URI = os.environ.get("NIYAM_HYDRADB_URI")


@pytest.fixture(autouse=True)
def graph_endpoint(request, hermetic_environment, monkeypatch):
    if request.node.get_closest_marker("live"):
        if _LIVE_URI:
            monkeypatch.setenv("NIYAM_HYDRADB_URI", _LIVE_URI)
        else:
            monkeypatch.delenv("NIYAM_HYDRADB_URI", raising=False)
        get_settings.cache_clear()
