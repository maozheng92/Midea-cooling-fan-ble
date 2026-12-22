"""Base entity for Midea 凉霸."""

from __future__ import annotations

from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DEFAULT_NAME, DOMAIN, MANUFACTURER
from .coordinator import CoolbathCoordinator


class CoolbathEntity(CoordinatorEntity[CoolbathCoordinator]):
    """Shared device info for 凉霸 entities."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: CoolbathCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._key = key
        self._attr_unique_id = f"{coordinator.address}_{key}"

    @property
    def device_info(self) -> DeviceInfo:
        model = self.coordinator.device_model or ("v2" if self.coordinator.is_v2 else "ble")
        return DeviceInfo(
            identifiers={(DOMAIN, self.coordinator.address)},
            connections={(CONNECTION_BLUETOOTH, self.coordinator.address)},
            manufacturer=MANUFACTURER,
            model=f"凉霸 {model}",
            name=self.coordinator.entry.title or DEFAULT_NAME,
        )

    @property
    def available(self) -> bool:
        return self.coordinator.available
