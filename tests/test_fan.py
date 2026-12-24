"""Fan entity tests: 摆风 is oscillation on the fan, gated by swing capability."""

from __future__ import annotations

import sys
import types
from enum import IntFlag
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest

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
    components = _ensure_module("homeassistant.components")
    fan = _ensure_module("homeassistant.components.fan")
    switch = _ensure_module("homeassistant.components.switch")
    button = _ensure_module("homeassistant.components.button")
    bluetooth = _ensure_module("homeassistant.components.bluetooth")
    config_entries = _ensure_module("homeassistant.config_entries")
    core = _ensure_module("homeassistant.core")
    helpers = _ensure_module("homeassistant.helpers")
    device_registry = _ensure_module("homeassistant.helpers.device_registry")
    entity_platform = _ensure_module("homeassistant.helpers.entity_platform")
    update_coordinator = _ensure_module("homeassistant.helpers.update_coordinator")

    class FanEntityFeature(IntFlag):
        SET_SPEED = 1
        OSCILLATE = 2
        DIRECTION = 4
        PRESET_MODE = 8
        TURN_OFF = 16
        TURN_ON = 32

    class FanEntity:
        pass

    class SwitchEntity:
        pass

    class ButtonEntity:
        pass

    class ConfigEntry:
        def __init__(self) -> None:
            self.entry_id = "test"
            self.title = "凉霸"
            self.data = {
                "address": "AA:BB:CC:DD:EE:FF",
                "protocol_addr": "7da849700000",
                "is_v2": True,
                "device_model": "0",
                "function_des": "",
            }

    class HomeAssistant:
        data: dict[str, Any]

    class DeviceInfo(dict):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(**kwargs)

    class CoordinatorEntity:
        def __class_getitem__(cls, _item):
            return cls

        def __init__(self, coordinator) -> None:
            self.coordinator = coordinator

    if not hasattr(bluetooth, "async_register_callback"):
        bluetooth.async_register_callback = lambda *args, **kwargs: (lambda: None)
        bluetooth.async_last_service_info = lambda *args, **kwargs: None
        bluetooth.async_ble_device_from_address = lambda *args, **kwargs: None

        class BluetoothServiceInfoBleak:
            def __init__(self, manufacturer_data: dict[int, bytes], rssi: int = -50) -> None:
                self.manufacturer_data = manufacturer_data
                self.rssi = rssi

        class BluetoothChange:
            ADVERTISEMENT = "advertisement"

        class BluetoothScanningMode:
            ACTIVE = "active"

        bluetooth.BluetoothServiceInfoBleak = BluetoothServiceInfoBleak
        bluetooth.BluetoothChange = BluetoothChange
        bluetooth.BluetoothScanningMode = BluetoothScanningMode

    if not hasattr(update_coordinator, "DataUpdateCoordinator"):

        class DataUpdateCoordinator:
            def __class_getitem__(cls, _item):
                return cls

            def __init__(self, hass, logger, name=None) -> None:
                self.hass = hass
                self.logger = logger
                self.name = name
                self.data = None

            def async_set_updated_data(self, data) -> None:
                self.data = data

            def async_update_listeners(self) -> None:
                return None

        update_coordinator.DataUpdateCoordinator = DataUpdateCoordinator

    fan.FanEntity = FanEntity
    fan.FanEntityFeature = FanEntityFeature
    switch.SwitchEntity = SwitchEntity
    button.ButtonEntity = ButtonEntity
    config_entries.ConfigEntry = getattr(config_entries, "ConfigEntry", ConfigEntry)
    core.HomeAssistant = getattr(core, "HomeAssistant", HomeAssistant)
    core.callback = getattr(core, "callback", lambda func: func)
    device_registry.CONNECTION_BLUETOOTH = "bluetooth"
    device_registry.DeviceInfo = DeviceInfo
    entity_platform.AddEntitiesCallback = object
    update_coordinator.CoordinatorEntity = CoordinatorEntity

    ha.components = components
    components.fan = fan
    components.switch = switch
    components.button = button
    components.bluetooth = bluetooth
    helpers.device_registry = device_registry
    helpers.entity_platform = entity_platform
    helpers.update_coordinator = update_coordinator


_install_homeassistant_stubs()

from custom_components.midea_coolbath.button import BUTTONS  # noqa: E402
from custom_components.midea_coolbath.fan import CoolbathFan  # noqa: E402
from custom_components.midea_coolbath.protocol import parse_payload_v2  # noqa: E402
from custom_components.midea_coolbath.switch import SWITCHES, async_setup_entry as setup_switches  # noqa: E402
from homeassistant.components.fan import FanEntityFeature  # noqa: E402


class FakeCoordinator:
    def __init__(self, *, function_des: str = "", device_model: str = "", data: dict | None = None) -> None:
        self.address = "AA:BB:CC:DD:EE:FF"
        self.function_des = function_des
        self.device_model = device_model
        self.is_v2 = bool(function_des)
        self.data = data if data is not None else {}
        self.available = True
        self.entry = types.SimpleNamespace(title="凉霸")
        self.async_send_cmd = AsyncMock()

    @property
    def capabilities(self) -> dict[str, bool]:
        from custom_components.midea_coolbath.capabilities import get_fun_support

        return get_fun_support(self.function_des, self.device_model)

    @property
    def supports_brightness(self) -> bool:
        from custom_components.midea_coolbath.capabilities import brightness_supported

        return brightness_supported(self.device_model, self.is_v2, self.function_des)


def test_switch_table_does_not_include_swing():
    assert all(item[0] != "swing" for item in SWITCHES)
    assert all(item[1] != "摆风" for item in SWITCHES)


@pytest.mark.asyncio
async def test_switch_setup_skips_swing_when_device_supports_it():
    coordinator = FakeCoordinator(function_des="2200", device_model="0")
    hass = types.SimpleNamespace(data={"midea_coolbath": {"test": coordinator}})
    entry = types.SimpleNamespace(entry_id="test")
    added: list[Any] = []

    await setup_switches(hass, entry, added.extend)

    names = [entity._attr_name for entity in added]
    assert "摆风" not in names
    assert "夜灯" not in names


def test_strong_and_soft_buttons_are_kept():
    names = [item[1] for item in BUTTONS]
    assert "强吹风" in names
    assert "弱吹风" in names


def test_fan_does_not_expose_strong_or_soft_presets():
    fan = CoolbathFan(FakeCoordinator(function_des="2200", device_model="0"))
    assert fan._attr_preset_modes in (None, [])
    assert FanEntityFeature.PRESET_MODE not in fan._attr_supported_features
    fan.coordinator.data = {"KITCHEN_WIND_STRONG": True}
    assert fan.preset_mode is None
    assert fan.percentage == 100
    fan.coordinator.data = {"KITCHEN_WIND_SOFT": True}
    assert fan.preset_mode is None
    assert fan.percentage == 50


def test_fan_keeps_vent_preset_when_supported():
    fan = CoolbathFan(FakeCoordinator(function_des="", device_model="03"))
    assert fan._attr_preset_modes == ["换气"]
    assert FanEntityFeature.PRESET_MODE in fan._attr_supported_features
    fan.coordinator.data = {"BATH_VENTILATE": True}
    assert fan.preset_mode == "换气"


def test_fan_exposes_oscillation_when_swing_supported():
    fan = CoolbathFan(FakeCoordinator(function_des="2200", device_model="0"))
    assert FanEntityFeature.OSCILLATE in fan._attr_supported_features


def test_fan_hides_oscillation_when_swing_unsupported():
    fan = CoolbathFan(FakeCoordinator(function_des="", device_model="0"))
    assert FanEntityFeature.OSCILLATE not in fan._attr_supported_features
    assert fan.oscillating is None


def test_fan_oscillating_follows_bath_swing_status():
    coordinator = FakeCoordinator(
        function_des="2200",
        device_model="0",
        data={"BATH_SWING": True, "KITCHEN_WIND_SOFT": True},
    )
    fan = CoolbathFan(coordinator)
    assert fan.oscillating is True
    coordinator.data["BATH_SWING"] = False
    assert fan.oscillating is False
    del coordinator.data["BATH_SWING"]
    assert fan.oscillating is None


def test_fan_oscillating_follows_parsed_v2_status_payload():
    coordinator = FakeCoordinator(function_des="2200", device_model="0")
    fan = CoolbathFan(coordinator)
    coordinator.data = parse_payload_v2("0132018200195001020503")
    assert fan.oscillating is True
    coordinator.data = parse_payload_v2("0132018200194001020503")
    assert fan.oscillating is False


@pytest.mark.asyncio
async def test_fan_oscillate_sends_bath_swing_toggle():
    coordinator = FakeCoordinator(
        function_des="2200",
        device_model="0",
        data={"BATH_SWING": False},
    )
    fan = CoolbathFan(coordinator)

    await fan.async_oscillate(True)
    coordinator.async_send_cmd.assert_awaited_once_with("BATH_SWING")

    coordinator.async_send_cmd.reset_mock()
    coordinator.data["BATH_SWING"] = True
    await fan.async_oscillate(True)
    coordinator.async_send_cmd.assert_not_awaited()

    await fan.async_oscillate(False)
    coordinator.async_send_cmd.assert_awaited_once_with("BATH_SWING")


@pytest.mark.asyncio
async def test_fan_rejects_strong_and_soft_as_preset_commands():
    coordinator = FakeCoordinator(function_des="2200", device_model="0")
    fan = CoolbathFan(coordinator)
    await fan.async_set_preset_mode("强吹风")
    await fan.async_set_preset_mode("弱吹风")
    coordinator.async_send_cmd.assert_not_awaited()


@pytest.mark.asyncio
async def test_fan_oscillate_is_ignored_without_swing_capability():
    coordinator = FakeCoordinator(function_des="", device_model="0", data={"BATH_SWING": False})
    fan = CoolbathFan(coordinator)
    await fan.async_oscillate(True)
    coordinator.async_send_cmd.assert_not_awaited()
