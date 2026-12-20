"""
Global pytest configuration (W14).

Prevents local developer `.env` files from leaking into unit tests (e.g., overriding
class defaults like `screen_mode='legacy'`). Explicit env vars set via `monkeypatch.setenv`
or `os.environ` inside a test still work normally.
"""
from __future__ import annotations

import pytest

from trader.config.settings import Settings, get_settings


@pytest.fixture(autouse=True)
def _isolate_settings_from_dotenv(monkeypatch):
    monkeypatch.setattr(Settings, "model_config", {**Settings.model_config, "env_file": None})
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
