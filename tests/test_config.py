"""config.toml must stay valid: every source points to a provider and has a known schedule."""

from __future__ import annotations

from pathlib import Path

import pytest

from mriaka.config import load_config, validate_config

CONFIG = Path(__file__).resolve().parents[1] / "config.toml"


@pytest.fixture
def cfg():
    return load_config(CONFIG)


def test_real_config_is_valid(cfg):
    validate_config(cfg)  # load_config already calls it; this makes the intent explicit
