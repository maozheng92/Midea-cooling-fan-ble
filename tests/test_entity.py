"""Device info tests: V2 placeholder model 0 displays as 凉霸 B3P."""

from __future__ import annotations

import sys
import types
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _ensure_module(name: str) -> types.ModuleType:
    module = sys.modules.get(name)
    if module is None:
        module = types.ModuleType(name)
        sys.modules[name] = module
    return module


def _install_homeassistant_stubs() -> None:
    ha = _ensure_module("homeassistant")
    helpers = _ensure_module("homeassistant.helpers")
    device_registry = _ensure_module("homeassistant.helpers.device_registry")
    update_coordinator = _ensure_module("homeassistant.helpers.update_coordinator")

    class DeviceInfo(dict):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(**kwargs)

    class CoordinatorEntity:
        def __class_getitem__(cls, _item):
            return cls

        def __init__(self, coordinator) -> None:
            self.coordinator = coordinator

    device_registry.CONNECTION_BLUETOOTH = "bluetooth"
    device_registry.DeviceInfo = DeviceInfo
    update_coordinator.CoordinatorEntity = CoordinatorEntity
    ha.helpers = helpers
    helpers.device_registry = device_registry
    helpers.update_coordinator = update_coordinator


_install_homeassistant_stubs()

from custom_components.midea_coolbath.const import (  # noqa: E402
    DEFAULT_NAME,
    MANUFACTURER,
    V2_DISPLAY_NAME,
    default_device_name,
    device_model_display,
    device_registry_name,
)
from custom_components.midea_coolbath.entity import CoolbathEntity  # noqa: E402


class FakeCoordinator:
    def __init__(
        self,
        *,
        device_model: str = "",
        is_v2: bool = False,
        title: str = DEFAULT_NAME,
    ) -> None:
        self.address = "AA:BB:CC:DD:EE:FF"
        self.device_model = device_model
        self.is_v2 = is_v2
        self.available = True
        self.entry = types.SimpleNamespace(title=title)


def test_v2_placeholder_model_displays_as_b3p():
    entity = CoolbathEntity(FakeCoordinator(device_model="0", is_v2=True), "fan")
    info = entity.device_info
    assert info["model"] == "凉霸 B3P"
    assert info["name"] == "凉霸 B3P"
    assert info["manufacturer"] == "美的"
    assert "0" not in info["model"]
    assert info["model"] != "凉霸 0"


def test_existing_v2_entry_titled_liangba_upgrades_display_name():
    entity = CoolbathEntity(
        FakeCoordinator(device_model="0", is_v2=True, title="凉霸"),
        "fan",
    )
    info = entity.device_info
    assert info["name"] == V2_DISPLAY_NAME
    assert info["model"] == V2_DISPLAY_NAME
    assert info["manufacturer"] == MANUFACTURER


def test_user_renamed_v2_device_keeps_custom_title():
    entity = CoolbathEntity(
        FakeCoordinator(device_model="0", is_v2=True, title="卫生间凉霸"),
        "fan",
    )
    info = entity.device_info
    assert info["name"] == "卫生间凉霸"
    assert info["model"] == "凉霸 B3P"
    assert info["manufacturer"] == "美的"


def test_v1_protocol_models_stay_in_device_info():
    for model in ("03", "07", "23", "63", "e7"):
        entity = CoolbathEntity(
            FakeCoordinator(device_model=model, is_v2=False, title="凉霸"),
            "fan",
        )
        info = entity.device_info
        assert info["model"] == f"凉霸 {model}"
        assert info["name"] == "凉霸"
        assert info["manufacturer"] == "美的"
        assert "B3P" not in info["model"]
        assert "B3P" not in info["name"]


def test_display_helpers_do_not_treat_v1_bytes_as_b3p():
    assert default_device_name("0", True) == "凉霸 B3P"
    assert device_model_display("0", True) == "凉霸 B3P"
    assert device_registry_name("凉霸", "0", True) == "凉霸 B3P"
    assert default_device_name("03", False) == "凉霸"
    assert device_model_display("03", False) == "凉霸 03"
    assert device_model_display("e7", False) == "凉霸 e7"
