"""Base entity for Midea 凉霸."""

from __future__ import annotations

from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER, device_model_display, device_registry_name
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
        return DeviceInfo(
            identifiers={(DOMAIN, self.coordinator.address)},
            connections={(CONNECTION_BLUETOOTH, self.coordinator.address)},
            manufacturer=MANUFACTURER,
            model=device_model_display(self.coordinator.device_model, self.coordinator.is_v2),
            name=device_registry_name(
                self.coordinator.entry.title,
                self.coordinator.device_model,
                self.coordinator.is_v2,
            ),
        )

    @property
    def available(self) -> bool:
        return self.coordinator.available
