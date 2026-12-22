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
    ("standby", "待机", "BATH_ALL_OFF"),
    ("bright_plus", "亮度+", "BATH_BRIGHT_PLUS"),
    ("bright_minus", "亮度-", "BATH_BRIGHT_MINUS"),
    ("strong", "强吹风", "KITCHEN_WIND_STRONG"),
    ("soft", "吹风", "KITCHEN_WIND_SOFT"),
    ("bath_wind", "吹风模式", "BATH_WIND"),
    ("delay_close", "延时关", "BATH_DELAY_CLOSE"),
    ("temp_add", "温度+", "BATH_TEMPERATURE_ADD"),
    ("temp_sub", "温度-", "BATH_TEMPERATURE_SUB"),
    ("radar", "雷达", "BATH_RADAR"),
    ("setting", "设置", "BATH_SETTING"),
    ("query", "查询状态", "QUERY"),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: CoolbathCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(CoolbathButton(coordinator, key, name, cmd) for key, name, cmd in BUTTONS)


class CoolbathButton(CoolbathEntity, ButtonEntity):
    def __init__(self, coordinator: CoolbathCoordinator, key: str, name: str, cmd: str) -> None:
        super().__init__(coordinator, key)
        self._attr_name = name
        self._cmd = cmd

    async def async_press(self) -> None:
        await self.coordinator.async_send_cmd(self._cmd)
