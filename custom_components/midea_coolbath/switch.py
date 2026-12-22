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
    ("dry", "干燥", "BATH_DRY", "BATH_DRY"),
    ("auto", "安心沐浴", "BATH_AUTO", "BATH_AUTO"),
    ("warm_soft", "弱暖", "BATH_WARM_SOFT", "BATH_WARM_SOFT"),
    ("warm_strong", "强暖", "BATH_WARM_STRONG", "BATH_WARM_STRONG"),
    ("warm_up", "取暖", "BATH_WARM_UP", "BATH_WARM_UP"),
    ("smell", "除味", "BATH_SMELL", "BATH_SMELL"),
    ("swing_ud", "上下摆风", "BATH_SWING_UD", "BATH_SWING_UD"),
    ("swing_lr", "左右摆风", "BATH_SWING_LR", "BATH_SWING_LR"),
    ("wind_follow", "风随人动", "BATH_WIND_FOLLOW", "BATH_WIND_FOLLOW"),
    ("wind_avoid", "风避人吹", "BATH_WIND_AVOID", "BATH_WIND_AVOID"),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: CoolbathCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[SwitchEntity] = [
        CoolbathSwitch(coordinator, key, name, state_key, cmd)
        for key, name, state_key, cmd in SWITCHES
    ]
    entities.append(CoolbathDelaySwitch(coordinator))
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


class CoolbathDelaySwitch(CoolbathEntity, SwitchEntity):
    """延时关. Command 14 is the only delay opcode in the main package."""

    _attr_name = "延时关"

    def __init__(self, coordinator: CoolbathCoordinator) -> None:
        super().__init__(coordinator, "delay_close")

    @property
    def is_on(self) -> bool | None:
        data = self.coordinator.data or {}
        if "BATH_DELAY_CLOSE" not in data:
            return None
        return int(data.get("BATH_DELAY_CLOSE") or 0) > 0

    async def async_turn_on(self, **kwargs: Any) -> None:
        if self.is_on is not True:
            await self.coordinator.async_send_cmd("BATH_DELAY_CLOSE")

    async def async_turn_off(self, **kwargs: Any) -> None:
        if self.is_on is not False:
            await self.coordinator.async_send_cmd("BATH_DELAY_CLOSE")
