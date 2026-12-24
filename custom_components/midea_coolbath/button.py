"""Buttons for relative 凉霸 commands."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import CoolbathCoordinator
from .entity import CoolbathEntity

BUTTONS = (
    ("standby", "待机", "BATH_ALL_OFF", None),
    ("bright_plus", "亮度+", "BATH_BRIGHT_PLUS", "brightness"),
    ("bright_minus", "亮度-", "BATH_BRIGHT_MINUS", "brightness"),
    ("strong", "强吹风", "KITCHEN_WIND_STRONG", None),
    ("soft", "弱吹风", "KITCHEN_WIND_SOFT", None),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: CoolbathCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        CoolbathButton(coordinator, key, name, cmd)
        for key, name, cmd, capability in BUTTONS
        if capability != "brightness" or coordinator.supports_brightness
    )


class CoolbathButton(CoolbathEntity, ButtonEntity):
    def __init__(self, coordinator: CoolbathCoordinator, key: str, name: str, cmd: str) -> None:
        super().__init__(coordinator, key)
        self._attr_name = name
        self._cmd = cmd

    async def async_press(self) -> None:
        await self.coordinator.async_send_cmd(self._cmd)
