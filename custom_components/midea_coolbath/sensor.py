"""Sensors for 凉霸 status fields."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .capabilities import has_capability
from .const import DOMAIN
from .coordinator import CoolbathCoordinator
from .entity import CoolbathEntity
from .protocol import blow_level, env_temperature_celsius

SENSORS = (
    ("brightness", "照明亮度", "BATH_BRIGHT", PERCENTAGE, None, "brightness"),
    ("blow_gear", "吹风档位", "BLOW_GEAR", None, SensorStateClass.MEASUREMENT, None),
    ("vent_gear", "换气档位", "VENT_GEAR", None, SensorStateClass.MEASUREMENT, "vent"),
    ("smell_level", "除味档位", "SMELL_LEVEL", None, SensorStateClass.MEASUREMENT, "smell"),
    ("env_temp", "环境温度", "BATH_TEMPERATURE_ENV", UnitOfTemperature.CELSIUS, SensorStateClass.MEASUREMENT, "temperature"),
    ("rssi", "信号强度", "_rssi", "dBm", SensorStateClass.MEASUREMENT, None),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: CoolbathCoordinator = hass.data[DOMAIN][entry.entry_id]
    support = coordinator.capabilities
    # cool-bath getFunSupport: V2 functionDes always sets temperature; V1 uses
    # model bit0. The control page never draws a temperature readout, and this
    # sensor is omitted when that flag is missing or false.
    async_add_entities(
        CoolbathSensor(coordinator, key, name, state_key, unit, state_class)
        for key, name, state_key, unit, state_class, capability in SENSORS
        if capability is None
        or (capability == "brightness" and coordinator.supports_brightness)
        or (capability != "brightness" and has_capability(support, capability))
    )


class CoolbathSensor(CoolbathEntity, SensorEntity):
    def __init__(
        self,
        coordinator: CoolbathCoordinator,
        key: str,
        name: str,
        state_key: str,
        unit: str | None,
        state_class: SensorStateClass | None,
    ) -> None:
        super().__init__(coordinator, key)
        self._attr_name = name
        self._state_key = state_key
        self._attr_native_unit_of_measurement = unit
        self._attr_state_class = state_class

    @property
    def native_value(self):
        data = self.coordinator.data or {}
        if self._state_key == "BATH_TEMPERATURE_ENV":
            if "BATH_TEMPERATURE_ENV" not in data:
                return None
            return env_temperature_celsius(data)
        if self._state_key == "BLOW_GEAR":
            return blow_level(data)
        if self._state_key not in data:
            return None
        return data.get(self._state_key)
