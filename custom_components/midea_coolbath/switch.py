"""Switch entities for 凉霸 toggles recovered from the mini program."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import CoolbathCoordinator
from .entity import CoolbathEntity

SWITCHES = (
    ("swing", "摆风", "BATH_SWING", "BATH_SWING"),
    ("night", "夜灯", "BATH_NIGHT_LAMP", "BATH_NIGHT_LAMP"),
    ("anion", "负离子", "BATH_ANION", "BATH_ANION"),
    ("vent", "换气", "BATH_VENTILATE", "BATH_VENTILATE"),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: CoolbathCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        CoolbathSwitch(coordinator, key, name, state_key, cmd)
        for key, name, state_key, cmd in SWITCHES
    )


class CoolbathSwitch(CoolbathEntity, SwitchEntity):
    def __init__(
        self,
        coordinator: CoolbathCoordinator,
        key: str,
        name: str,
        state_key: str,
        cmd: str,
    ) -> None:
        super().__init__(coordinator, key)
        self._attr_name = name
        self._state_key = state_key
        self._cmd = cmd

    @property
    def is_on(self) -> bool | None:
        data = self.coordinator.data or {}
        if self._state_key not in data:
            return None
        return bool(data.get(self._state_key))

    async def async_turn_on(self, **kwargs: Any) -> None:
        if not self.is_on:
            await self.coordinator.async_send_cmd(self._cmd)

    async def async_turn_off(self, **kwargs: Any) -> None:
        if self.is_on:
            await self.coordinator.async_send_cmd(self._cmd)
