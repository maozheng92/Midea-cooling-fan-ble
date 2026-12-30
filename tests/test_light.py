"""Light entity tests: 夜灯 folds into 照明 as two brightness levels."""

from __future__ import annotations

import sys
import types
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
    light = _ensure_module("homeassistant.components.light")
    switch = _ensure_module("homeassistant.components.switch")
    bluetooth = _ensure_module("homeassistant.components.bluetooth")
    config_entries = _ensure_module("homeassistant.config_entries")
    core = _ensure_module("homeassistant.core")
    helpers = _ensure_module("homeassistant.helpers")
    device_registry = _ensure_module("homeassistant.helpers.device_registry")
    entity_platform = _ensure_module("homeassistant.helpers.entity_platform")
    update_coordinator = _ensure_module("homeassistant.helpers.update_coordinator")

    class ColorMode:
        ONOFF = "onoff"
        BRIGHTNESS = "brightness"

    class LightEntity:
        @property
        def supported_color_modes(self):
            return getattr(self, "_attr_supported_color_modes", None)

    class SwitchEntity:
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

    light.ColorMode = ColorMode
    light.LightEntity = LightEntity
    switch.SwitchEntity = SwitchEntity
    config_entries.ConfigEntry = getattr(config_entries, "ConfigEntry", ConfigEntry)
    core.HomeAssistant = getattr(core, "HomeAssistant", HomeAssistant)
    core.callback = getattr(core, "callback", lambda func: func)
    device_registry.CONNECTION_BLUETOOTH = "bluetooth"
    device_registry.DeviceInfo = DeviceInfo
    entity_platform.AddEntitiesCallback = object
    update_coordinator.CoordinatorEntity = CoordinatorEntity

    ha.components = components
    components.light = light
    components.switch = switch
    components.bluetooth = bluetooth
    helpers.device_registry = device_registry
    helpers.entity_platform = entity_platform
    helpers.update_coordinator = update_coordinator


_install_homeassistant_stubs()

from custom_components.midea_coolbath.light import (  # noqa: E402
    MAIN_BRIGHTNESS,
    NIGHT_BRIGHTNESS,
    CoolbathLight,
)
from custom_components.midea_coolbath.switch import SWITCHES, async_setup_entry as setup_switches  # noqa: E402
from homeassistant.components.light import ColorMode  # noqa: E402


class FakeCoordinator:
    def __init__(
        self,
        *,
        function_des: str = "",
        device_model: str = "",
        is_v2: bool | None = None,
        data: dict | None = None,
        supports_brightness: bool | None = None,
        lamp_exclusive: bool = True,
    ) -> None:
        self.address = "AA:BB:CC:DD:EE:FF"
        self.function_des = function_des
        self.device_model = device_model
        self.is_v2 = bool(function_des) if is_v2 is None else is_v2
        self.data = data if data is not None else {}
        self.available = True
        self.entry = types.SimpleNamespace(title="凉霸")
        self.async_send_cmd = AsyncMock(side_effect=self._apply_cmd)
        self._supports_brightness = supports_brightness
        self._lamp_exclusive = lamp_exclusive
        self.sent: list[str] = []

    async def _apply_cmd(self, key: str) -> None:
        self.sent.append(key)
        data = dict(self.data or {})
        if key == "BATH_LAMP":
            lamp_on = not bool(data.get("BATH_LAMP"))
            data["BATH_LAMP"] = lamp_on
            if self._lamp_exclusive and lamp_on:
                data["BATH_NIGHT_LAMP"] = False
        elif key == "BATH_NIGHT_LAMP":
            night_on = not bool(data.get("BATH_NIGHT_LAMP"))
            data["BATH_NIGHT_LAMP"] = night_on
            if self._lamp_exclusive and night_on:
                data["BATH_LAMP"] = False
        self.data = data

    @property
    def capabilities(self) -> dict[str, bool]:
        from custom_components.midea_coolbath.capabilities import get_fun_support

        return get_fun_support(self.function_des, self.device_model)

    @property
    def supports_brightness(self) -> bool:
        if self._supports_brightness is not None:
            return self._supports_brightness
        from custom_components.midea_coolbath.capabilities import brightness_supported

        return brightness_supported(self.device_model, self.is_v2, self.function_des)


def _sent(coordinator: FakeCoordinator) -> list[str]:
    return list(coordinator.sent)


def test_light_without_night_stays_onoff():
    light = CoolbathLight(FakeCoordinator(device_model="03"))
    assert light.supported_color_modes == {ColorMode.ONOFF}
    light.coordinator.data = {"BATH_LAMP": True, "BATH_NIGHT_LAMP": True}
    assert light.is_on is True
    assert light.brightness is None
    assert light.extra_state_attributes == {"bath_lamp": True}


def test_night_capable_light_uses_two_brightness_levels():
    light = CoolbathLight(FakeCoordinator(function_des="2200", device_model="0"))
    assert light.supported_color_modes == {ColorMode.BRIGHTNESS}

    light.coordinator.data = {"BATH_LAMP": False, "BATH_NIGHT_LAMP": True, "BATH_BRIGHT": 40}
    assert light.is_on is True
    assert light.brightness == NIGHT_BRIGHTNESS
    assert light.extra_state_attributes == {"bath_lamp": False, "bath_night_lamp": True}

    light.coordinator.data = {"BATH_LAMP": True, "BATH_NIGHT_LAMP": False}
    assert light.is_on is True
    assert light.brightness == MAIN_BRIGHTNESS

    light.coordinator.data = {"BATH_LAMP": False, "BATH_NIGHT_LAMP": False}
    assert light.is_on is False
    assert light.brightness is None


@pytest.mark.asyncio
async def test_low_brightness_uses_night_lamp_command_and_state():
    coordinator = FakeCoordinator(
        function_des="2200",
        device_model="0",
        data={"BATH_LAMP": False, "BATH_NIGHT_LAMP": False},
    )
    light = CoolbathLight(coordinator)

    await light.async_turn_on(brightness=NIGHT_BRIGHTNESS)
    assert _sent(coordinator) == ["BATH_NIGHT_LAMP"]

    coordinator.sent.clear()
    coordinator.data = {"BATH_LAMP": True, "BATH_NIGHT_LAMP": False}
    await light.async_turn_on(brightness=1)
    assert _sent(coordinator) == ["BATH_NIGHT_LAMP"]
    assert coordinator.data["BATH_NIGHT_LAMP"] is True
    assert coordinator.data["BATH_LAMP"] is False


@pytest.mark.asyncio
async def test_high_brightness_uses_main_lamp_command_and_state():
    coordinator = FakeCoordinator(
        function_des="2200",
        device_model="0",
        data={"BATH_LAMP": False, "BATH_NIGHT_LAMP": True},
    )
    light = CoolbathLight(coordinator)

    await light.async_turn_on(brightness=MAIN_BRIGHTNESS)
    assert _sent(coordinator) == ["BATH_LAMP"]
    assert coordinator.data["BATH_LAMP"] is True
    assert coordinator.data["BATH_NIGHT_LAMP"] is False

    coordinator.sent.clear()
    coordinator.data = {"BATH_LAMP": True, "BATH_NIGHT_LAMP": False}
    await light.async_turn_on(brightness=MAIN_BRIGHTNESS)
    assert _sent(coordinator) == []


@pytest.mark.asyncio
async def test_brightness_switch_turns_off_leftover_lamp_when_both_stay_on(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(
        "custom_components.midea_coolbath.light.LAMP_SWITCH_WAIT_SECONDS", 0
    )
    coordinator = FakeCoordinator(
        function_des="2200",
        device_model="0",
        data={"BATH_LAMP": False, "BATH_NIGHT_LAMP": True},
        lamp_exclusive=False,
    )
    light = CoolbathLight(coordinator)

    await light.async_turn_on(brightness=MAIN_BRIGHTNESS)
    assert _sent(coordinator) == ["BATH_LAMP", "BATH_NIGHT_LAMP"]
    assert coordinator.data["BATH_LAMP"] is True
    assert coordinator.data["BATH_NIGHT_LAMP"] is False


@pytest.mark.asyncio
async def test_turn_on_without_brightness_uses_main_lamp():
    coordinator = FakeCoordinator(
        function_des="2200",
        device_model="0",
        data={"BATH_LAMP": False, "BATH_NIGHT_LAMP": False},
    )
    light = CoolbathLight(coordinator)
    await light.async_turn_on()
    assert _sent(coordinator) == ["BATH_LAMP"]


@pytest.mark.asyncio
async def test_turn_off_clears_lamp_and_night_lamp():
    coordinator = FakeCoordinator(
        function_des="2200",
        device_model="0",
        data={"BATH_LAMP": True, "BATH_NIGHT_LAMP": True},
    )
    light = CoolbathLight(coordinator)
    assert light.is_on is True
    assert light.brightness == MAIN_BRIGHTNESS
    await light.async_turn_off()
    assert _sent(coordinator) == ["BATH_LAMP", "BATH_NIGHT_LAMP"]


@pytest.mark.asyncio
async def test_switch_setup_skips_night_when_folded_into_light():
    coordinator = FakeCoordinator(function_des="2200", device_model="0")
    hass = types.SimpleNamespace(data={"midea_coolbath": {"test": coordinator}})
    entry = types.SimpleNamespace(entry_id="test")
    added: list[Any] = []

    await setup_switches(hass, entry, added.extend)

    names = [entity._attr_name for entity in added]
    assert "夜灯" not in names
    assert "摆风" not in names


@pytest.mark.asyncio
async def test_onoff_light_still_toggles_bath_lamp():
    coordinator = FakeCoordinator(device_model="03", data={"BATH_LAMP": False})
    light = CoolbathLight(coordinator)
    await light.async_turn_on(brightness=NIGHT_BRIGHTNESS)
    assert _sent(coordinator) == ["BATH_LAMP"]


def test_v1_07_keeps_relative_brightness_without_night():
    light = CoolbathLight(FakeCoordinator(device_model="07", is_v2=False))
    assert light.supported_color_modes == {ColorMode.BRIGHTNESS}
    light.coordinator.data = {"BATH_LAMP": True, "BATH_BRIGHT": 40, "BATH_NIGHT_LAMP": False}
    assert light.brightness == round(40 * 255 / 100)
    assert "bath_night_lamp" not in light.extra_state_attributes


@pytest.mark.asyncio
async def test_v1_e7_keeps_real_brightness_and_night_switch():
    coordinator = FakeCoordinator(
        device_model="e7",
        is_v2=False,
        data={"BATH_LAMP": True, "BATH_BRIGHT": 50, "BATH_NIGHT_LAMP": True},
    )
    light = CoolbathLight(coordinator)
    assert light.supported_color_modes == {ColorMode.BRIGHTNESS}
    assert light.brightness == round(50 * 255 / 100)
    assert light.extra_state_attributes["bath_lamp"] is True
    assert light.extra_state_attributes["bath_night_lamp"] is True

    await light.async_turn_on(brightness=200)
    assert "BATH_BRIGHT_PLUS" in _sent(coordinator)
    assert "BATH_NIGHT_LAMP" not in _sent(coordinator)

    hass = types.SimpleNamespace(data={"midea_coolbath": {"test": coordinator}})
    entry = types.SimpleNamespace(entry_id="test")
    added: list[Any] = []
    await setup_switches(hass, entry, added.extend)
    names = [entity._attr_name for entity in added]
    assert "夜灯" in names
    assert any(item[0] == "night" for item in SWITCHES)
