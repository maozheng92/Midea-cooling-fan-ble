"""Light entity for the 凉霸 照明 switch."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import ColorMode, LightEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import CoolbathCoordinator
from .entity import CoolbathEntity
from .protocol import BRIGHTNESS_MODELS


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: CoolbathCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([CoolbathLight(coordinator)])


class CoolbathLight(CoolbathEntity, LightEntity):
    """首页开关 照明. Toggle uses BATH_LAMP; brightness is reported from status."""

    _attr_name = "照明"
    _attr_color_mode = ColorMode.ONOFF
    _attr_supported_color_modes = {ColorMode.ONOFF}

    def __init__(self, coordinator: CoolbathCoordinator) -> None:
        super().__init__(coordinator, "light")
        if coordinator.device_model in BRIGHTNESS_MODELS or coordinator.is_v2:
            self._attr_color_mode = ColorMode.BRIGHTNESS
            self._attr_supported_color_modes = {ColorMode.BRIGHTNESS}

    @property
    def is_on(self) -> bool | None:
        if "BATH_LAMP" not in (self.coordinator.data or {}):
            return None
        return bool(self.coordinator.data.get("BATH_LAMP"))

    @property
    def brightness(self) -> int | None:
        raw = (self.coordinator.data or {}).get("BATH_BRIGHT")
        if raw is None:
            return None
        value = int(raw)
        if value <= 100:
            return round(value * 255 / 100)
        return max(0, min(255, value))

    async def async_turn_on(self, **kwargs: Any) -> None:
        if not self.is_on:
            await self.coordinator.async_send_cmd("BATH_LAMP")
        brightness = kwargs.get("brightness")
        if brightness is None or ColorMode.BRIGHTNESS not in self.supported_color_modes:
            return
        current = self.brightness or 0
        cmd = "BATH_BRIGHT_PLUS" if brightness > current else "BATH_BRIGHT_MINUS"
        # Protocol only exposes relative brightness steps, not an absolute set command.
        if abs(brightness - current) >= 8:
            await self.coordinator.async_send_cmd(cmd)

    async def async_turn_off(self, **kwargs: Any) -> None:
        if self.is_on:
            await self.coordinator.async_send_cmd("BATH_LAMP")
