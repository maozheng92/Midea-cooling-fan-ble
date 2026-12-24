"""Switch entities for 凉霸 toggles recovered from the mini program."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .capabilities import has_capability, night_folded_into_light
from .const import DOMAIN
from .coordinator import CoolbathCoordinator
from .entity import CoolbathEntity

SWITCHES = (
    ("night", "夜灯", "BATH_NIGHT_LAMP", "BATH_NIGHT_LAMP", "night"),
    ("anion", "负离子", "BATH_ANION", "BATH_ANION", "anion"),
    ("vent", "换气", "BATH_VENTILATE", "BATH_VENTILATE", "vent"),
    ("smell", "除味", "BATH_SMELL", "BATH_SMELL", "smell"),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: CoolbathCoordinator = hass.data[DOMAIN][entry.entry_id]
    support = coordinator.capabilities
    fold_night = night_folded_into_light(support, brightness=coordinator.supports_brightness)
    entities: list[SwitchEntity] = [
        CoolbathSwitch(coordinator, key, name, state_key, cmd)
        for key, name, state_key, cmd, capability in SWITCHES
        if has_capability(support, capability) and not (capability == "night" and fold_night)
    ]
    async_add_entities(entities)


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
        if self.is_on is not True:
            await self.coordinator.async_send_cmd(self._cmd)

    async def async_turn_off(self, **kwargs: Any) -> None:
        if self.is_on is not False:
            await self.coordinator.async_send_cmd(self._cmd)
