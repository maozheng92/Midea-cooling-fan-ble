"""Sensors for 凉霸 status fields."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import CoolbathCoordinator
from .entity import CoolbathEntity

SENSORS = (
    ("brightness", "照明亮度", "BATH_BRIGHT", PERCENTAGE, None),
    ("blow_gear", "吹风档位", "BLOW_GEAR", None, SensorStateClass.MEASUREMENT),
    ("vent_gear", "换气档位", "VENT_GEAR", None, SensorStateClass.MEASUREMENT),
    ("delay", "延时关", "BATH_DELAY_CLOSE", "min", SensorStateClass.MEASUREMENT),
    ("smell_level", "除味档位", "SMELL_LEVEL", None, SensorStateClass.MEASUREMENT),
    ("temperature", "设定温度", "BATH_TEMPERATURE", UnitOfTemperature.CELSIUS, SensorStateClass.MEASUREMENT),
    ("env_temp", "环境温度", "BATH_TEMPERATURE_ENV", UnitOfTemperature.CELSIUS, SensorStateClass.MEASUREMENT),
    ("rssi", "信号强度", "_rssi", "dBm", SensorStateClass.MEASUREMENT),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: CoolbathCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        CoolbathSensor(coordinator, key, name, state_key, unit, state_class)
        for key, name, state_key, unit, state_class in SENSORS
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
        if self._state_key not in data:
            return None
        return data.get(self._state_key)
