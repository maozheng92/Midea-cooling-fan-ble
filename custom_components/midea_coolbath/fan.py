"""Fan entity for Midea 凉霸."""

from __future__ import annotations

from typing import Any

from homeassistant.components.fan import FanEntity, FanEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from .capabilities import has_capability
from .const import DOMAIN, PRESET_SOFT, PRESET_STRONG, PRESET_VENT
from .coordinator import CoolbathCoordinator
from .entity import CoolbathEntity
from .protocol import fan_is_on, fan_preset

PRESET_TO_CMD = {
    PRESET_VENT: "BATH_VENTILATE",
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: CoolbathCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([CoolbathFan(coordinator)])


class CoolbathFan(CoolbathEntity, FanEntity):
    """凉霸 fan: speed for 强吹风 / 弱吹风, optional 换气 and 摆风, off sends 待机."""

    _attr_name = "凉霸"
    _attr_speed_count = 2

    def __init__(self, coordinator: CoolbathCoordinator) -> None:
        super().__init__(coordinator, "fan")
        presets: list[str] = []
        if has_capability(coordinator.capabilities, "vent"):
            presets.append(PRESET_VENT)
        self._attr_preset_modes = presets or None
        self._supports_swing = has_capability(coordinator.capabilities, "swing")
        features = (
            FanEntityFeature.TURN_ON
            | FanEntityFeature.TURN_OFF
            | FanEntityFeature.SET_SPEED
        )
        if presets:
            features |= FanEntityFeature.PRESET_MODE
        if self._supports_swing:
            features |= FanEntityFeature.OSCILLATE
        self._attr_supported_features = features

    @property
    def is_on(self) -> bool | None:
        if not self.coordinator.data:
            return None
        return fan_is_on(self.coordinator.data)

    @property
    def preset_mode(self) -> str | None:
        preset = fan_preset(self.coordinator.data or {})
        if preset in (self._attr_preset_modes or []):
            return preset
        return None

    @property
    def percentage(self) -> int | None:
        preset = fan_preset(self.coordinator.data or {})
        if preset == PRESET_STRONG:
            return 100
        if preset in (PRESET_SOFT, PRESET_VENT):
            return 50
        if self.is_on:
            return 50
        return 0

    @property
    def oscillating(self) -> bool | None:
        if not self._supports_swing:
            return None
        data = self.coordinator.data or {}
        if "BATH_SWING" not in data:
            return None
        return bool(data.get("BATH_SWING"))

    async def async_turn_on(
        self,
        percentage: int | None = None,
        preset_mode: str | None = None,
        **kwargs: Any,
    ) -> None:
        if preset_mode:
            await self.async_set_preset_mode(preset_mode)
        elif percentage:
            await self.async_set_percentage(percentage)
        else:
            await self.coordinator.async_send_cmd("KITCHEN_WIND_SOFT")
        oscillating = kwargs.get("oscillating")
        if oscillating is not None:
            await self.async_oscillate(bool(oscillating))

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_send_cmd("BATH_ALL_OFF")

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        if preset_mode not in (self._attr_preset_modes or []):
            return
        cmd = PRESET_TO_CMD.get(preset_mode)
        if cmd:
            await self.coordinator.async_send_cmd(cmd)

    async def async_set_percentage(self, percentage: int) -> None:
        if percentage <= 0:
            await self.async_turn_off()
            return
        if percentage >= 75:
            await self.coordinator.async_send_cmd("KITCHEN_WIND_STRONG")
        else:
            await self.coordinator.async_send_cmd("KITCHEN_WIND_SOFT")

    async def async_oscillate(self, oscillating: bool) -> None:
        if not self._supports_swing:
            return
        current = self.oscillating
        if oscillating and current is not True:
            await self.coordinator.async_send_cmd("BATH_SWING")
        elif not oscillating and current is not False:
            await self.coordinator.async_send_cmd("BATH_SWING")
