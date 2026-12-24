"""Sensor tests: 吹风档位 follows cool-bath strong/weak wind bits."""

from __future__ import annotations

import sys
import types
from enum import Enum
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
    components = _ensure_module("homeassistant.components")
    sensor = _ensure_module("homeassistant.components.sensor")
    bluetooth = _ensure_module("homeassistant.components.bluetooth")
    config_entries = _ensure_module("homeassistant.config_entries")
    const = _ensure_module("homeassistant.const")
    core = _ensure_module("homeassistant.core")
    helpers = _ensure_module("homeassistant.helpers")
    device_registry = _ensure_module("homeassistant.helpers.device_registry")
    entity_registry = _ensure_module("homeassistant.helpers.entity_registry")
    entity_platform = _ensure_module("homeassistant.helpers.entity_platform")
    update_coordinator = _ensure_module("homeassistant.helpers.update_coordinator")

    class SensorStateClass(str, Enum):
        MEASUREMENT = "measurement"

    class SensorEntity:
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

    sensor.SensorEntity = SensorEntity
    sensor.SensorStateClass = getattr(sensor, "SensorStateClass", SensorStateClass)
    const.PERCENTAGE = getattr(const, "PERCENTAGE", "%")
    const.UnitOfTemperature = getattr(
        const, "UnitOfTemperature", types.SimpleNamespace(CELSIUS="°C")
    )
    config_entries.ConfigEntry = getattr(config_entries, "ConfigEntry", ConfigEntry)
    core.HomeAssistant = getattr(core, "HomeAssistant", HomeAssistant)
    core.callback = getattr(core, "callback", lambda func: func)
    device_registry.CONNECTION_BLUETOOTH = "bluetooth"
    device_registry.DeviceInfo = DeviceInfo
    entity_platform.AddEntitiesCallback = object
    update_coordinator.CoordinatorEntity = CoordinatorEntity

    class FakeEntityRegistry:
        def __init__(self) -> None:
            self.entities: dict[tuple[str, str, str], str] = {}
            self.removed: list[str] = []

        def async_get_entity_id(self, domain: str, platform: str, unique_id: str):
            return self.entities.get((domain, platform, unique_id))

        def async_remove(self, entity_id: str) -> None:
            self.removed.append(entity_id)
            for key, value in list(self.entities.items()):
                if value == entity_id:
                    del self.entities[key]

    registry = FakeEntityRegistry()
    entity_registry.async_get = lambda _hass: registry
    helpers.entity_registry = entity_registry

    ha.components = components
    ha.const = const
    ha.helpers = helpers
    components.sensor = sensor
    components.bluetooth = bluetooth
    helpers.device_registry = device_registry
    helpers.entity_platform = entity_platform
    helpers.update_coordinator = update_coordinator


_install_homeassistant_stubs()

from custom_components.midea_coolbath.protocol import parse_payload_v1, parse_payload_v2  # noqa: E402
from custom_components.midea_coolbath.sensor import CoolbathSensor, async_setup_entry  # noqa: E402
from homeassistant.components.sensor import SensorStateClass  # noqa: E402
import pytest  # noqa: E402


class FakeCoordinator:
    def __init__(
        self,
        data: dict | None = None,
        *,
        function_des: str = "",
        device_model: str = "0",
    ) -> None:
        self.address = "AA:BB:CC:DD:EE:FF"
        self.function_des = function_des
        self.device_model = device_model
        self.is_v2 = bool(function_des) or device_model == "0"
        self.data = data if data is not None else {}
        self.available = True
        self.entry = types.SimpleNamespace(title="凉霸")

    @property
    def capabilities(self) -> dict[str, bool]:
        from custom_components.midea_coolbath.capabilities import get_fun_support

        return get_fun_support(self.function_des, self.device_model)

    @property
    def supports_brightness(self) -> bool:
        from custom_components.midea_coolbath.capabilities import brightness_supported

        return brightness_supported(self.device_model, self.is_v2, self.function_des)


def _blow_sensor(data: dict) -> CoolbathSensor:
    return CoolbathSensor(
        FakeCoordinator(data),
        "blow_gear",
        "吹风档位",
        "BLOW_GEAR",
        None,
        SensorStateClass.MEASUREMENT,
    )


def test_blow_gear_sensor_reports_strong_and_soft_when_gear_byte_is_zero():
    # Parsed BLOW_GEAR stays 0; the sensor must still distinguish the modes.
    strong = parse_payload_v1("0001280004001a100000")
    soft = parse_payload_v1("0001280080001a100000")
    off = parse_payload_v1("0001280000001a100000")
    assert strong["BLOW_GEAR"] == 0
    assert soft["BLOW_GEAR"] == 0
    assert _blow_sensor(strong).native_value == 2
    assert _blow_sensor(soft).native_value == 1
    assert _blow_sensor(off).native_value == 0

    v2_strong = parse_payload_v2("013201040010195000020503")
    v2_soft = parse_payload_v2("013201800010195000020503")
    v2_off = parse_payload_v2("013201000010195000020503")
    assert v2_strong["BLOW_GEAR"] == 0
    assert v2_soft["BLOW_GEAR"] == 0
    assert _blow_sensor(v2_strong).native_value == 2
    assert _blow_sensor(v2_soft).native_value == 1
    assert _blow_sensor(v2_off).native_value == 0


async def _sensor_names(coordinator: FakeCoordinator, hass=None) -> list[str]:
    if hass is None:
        hass = types.SimpleNamespace()
    hass.data = {"midea_coolbath": {"test": coordinator}}
    entry = types.SimpleNamespace(entry_id="test")
    added: list[CoolbathSensor] = []
    await async_setup_entry(hass, entry, added.extend)
    return [entity._attr_name for entity in added]


@pytest.mark.asyncio
async def test_env_temp_sensor_is_not_created_for_cool_bath_devices():
    # The cool-bath page never draws temperature, including B3P-like V2
    # functionDes values where getFunSupport still sets temperature true.
    for coordinator in (
        FakeCoordinator(function_des="2200", device_model="0"),
        FakeCoordinator(function_des="22", device_model="0"),
        FakeCoordinator(function_des="", device_model="03"),
        FakeCoordinator(function_des="", device_model="e7"),
        FakeCoordinator(function_des="", device_model="0"),
        FakeCoordinator(function_des="", device_model=""),
    ):
        names = await _sensor_names(coordinator)
        assert "环境温度" not in names
        assert "吹风档位" in names


@pytest.mark.asyncio
async def test_setup_removes_leftover_env_temp_entity():
    from homeassistant.helpers import entity_registry as er

    coordinator = FakeCoordinator(function_des="22", device_model="0")
    hass = types.SimpleNamespace(data={"midea_coolbath": {"test": coordinator}})
    registry = er.async_get(hass)
    registry.entities[("sensor", "midea_coolbath", f"{coordinator.address}_env_temp")] = (
        "sensor.env_temp"
    )
    names = await _sensor_names(coordinator, hass)
    assert "环境温度" not in names
    assert registry.removed == ["sensor.env_temp"]
