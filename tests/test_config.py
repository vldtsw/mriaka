"""config.toml must stay valid: every source points to a provider and has a known schedule."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest

from mriaka.config import attributed_providers, load_config, validate_config

CONFIG = Path(__file__).resolve().parents[1] / "config.toml"


@pytest.fixture
def cfg():
    return load_config(CONFIG)


def test_real_config_is_valid(cfg):
    validate_config(cfg)  # load_config already calls it; this makes the intent explicit


def test_every_source_has_a_module_name(cfg):
    # <name> = module sources/<name>.py = partition source=<name>: it must be a valid identifier.
    assert all(name.isidentifier() for name in cfg["sources"])


def test_unknown_provider_fails(cfg):
    bad = copy.deepcopy(cfg)
    bad["sources"]["met_norway"]["provider"] = "met_norwey"
    with pytest.raises(ValueError, match="met_norway"):
        validate_config(bad)


def test_unknown_schedule_fails(cfg):
    bad = copy.deepcopy(cfg)
    bad["sources"]["cgo"]["schedule"] = "weekly"
    with pytest.raises(ValueError, match="cgo"):
        validate_config(bad)


def test_missing_title_fails(cfg):
    bad = copy.deepcopy(cfg)
    del bad["sources"]["nasa_power"]["title"]
    with pytest.raises(ValueError, match="nasa_power"):
        validate_config(bad)


def test_a_provider_on_the_site_without_attribution_fails(cfg):
    bad = copy.deepcopy(cfg)
    del bad["providers"]["noaa"]["credit"]
    with pytest.raises(ValueError, match=r"providers\.noaa.*credit"):
        validate_config(bad)


def test_a_provider_of_disabled_sources_needs_no_attribution(cfg):
    # Ogimet is disabled (after the MVP): nothing of it is on the site, so it has no attribution yet.
    assert "ogimet" not in attributed_providers(cfg)
    assert attributed_providers(cfg) == ["open_meteo", "nasa_power", "noaa", "cgo", "met_norway"]
