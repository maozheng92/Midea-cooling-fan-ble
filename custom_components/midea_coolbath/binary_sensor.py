"""Binary sensors for 凉霸 connectivity and connection mode."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import CoolbathCoordinator
from .entity import CoolbathEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: CoolbathCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            CoolbathOnlineSensor(coordinator),
            CoolbathBluetoothSensor(coordinator),
        ]
    )


class CoolbathOnlineSensor(CoolbathEntity, BinarySensorEntity):
    _attr_name = "在线"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(self, coordinator: CoolbathCoordinator) -> None:
        super().__init__(coordinator, "online")

    @property
    def is_on(self) -> bool:
        return self.coordinator.available


class CoolbathBluetoothSensor(CoolbathEntity, BinarySensorEntity):
    """连接方式: 蓝牙. On while a recent BLE advertisement or GATT link exists."""

    _attr_name = "蓝牙连接"

    def __init__(self, coordinator: CoolbathCoordinator) -> None:
        super().__init__(coordinator, "bluetooth")

    @property
    def is_on(self) -> bool:
        return self.coordinator.available or self.coordinator.gatt_connected

    @property
    def extra_state_attributes(self) -> dict[str, str]:
        return {
            "connection": "Bluetooth",
            "连接方式": "蓝牙",
            "protocol_addr": self.coordinator.protocol_addr,
            "device_model": self.coordinator.device_model,
        }
