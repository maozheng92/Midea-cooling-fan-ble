"""Light entity for the 凉霸 照明 switch."""

from __future__ import annotations

import asyncio
from typing import Any

from homeassistant.components.light import ColorMode, LightEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .capabilities import has_capability, night_folded_into_light
from .const import DOMAIN
from .coordinator import CoolbathCoordinator
from .entity import CoolbathEntity

# Home Assistant brightness values for the two real lamp states. The protocol
# has no intermediate night-lamp steps: 夜灯 is BATH_NIGHT_LAMP, 照明 is BATH_LAMP.
NIGHT_BRIGHTNESS = 128
MAIN_BRIGHTNESS = 255
# After switching 夜灯/照明, wait for the device status before deciding
# whether the previous lamp still needs its own toggle.
LAMP_SWITCH_WAIT_SECONDS = 1.2


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: CoolbathCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([CoolbathLight(coordinator)])


class CoolbathLight(CoolbathEntity, LightEntity):
    """首页开关 照明. Night-capable devices expose 夜灯 as the lower brightness."""

    _attr_name = "照明"
    _attr_color_mode = ColorMode.ONOFF
    _attr_supported_color_modes = {ColorMode.ONOFF}

    def __init__(self, coordinator: CoolbathCoordinator) -> None:
        super().__init__(coordinator, "light")
        support = coordinator.capabilities
        self._supports_night = has_capability(support, "night")
        self._night_levels = night_folded_into_light(
            support, brightness=coordinator.supports_brightness
        )
        self._relative_brightness = coordinator.supports_brightness
        if self._night_levels or self._relative_brightness:
            self._attr_color_mode = ColorMode.BRIGHTNESS
            self._attr_supported_color_modes = {ColorMode.BRIGHTNESS}

    def _data(self) -> dict[str, Any]:
        return self.coordinator.data or {}

    def _lamp_on(self) -> bool | None:
        data = self._data()
        if "BATH_LAMP" not in data:
            return None
        return bool(data.get("BATH_LAMP"))

    def _night_on(self) -> bool | None:
        data = self._data()
        if "BATH_NIGHT_LAMP" not in data:
            return None
        return bool(data.get("BATH_NIGHT_LAMP"))

    @property
    def is_on(self) -> bool | None:
        lamp = self._lamp_on()
        if not self._night_levels:
            return lamp
        night = self._night_on()
        if lamp is None and night is None:
            return None
        return bool(lamp) or bool(night)

    @property
    def brightness(self) -> int | None:
        if self._night_levels:
            if self._lamp_on():
                return MAIN_BRIGHTNESS
            if self._night_on():
                return NIGHT_BRIGHTNESS
            return None
        if not self._relative_brightness:
            return None
        raw = self._data().get("BATH_BRIGHT")
        if raw is None:
            return None
        value = int(raw)
        if value <= 100:
            return round(value * 255 / 100)
        return max(0, min(255, value))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self._data()
        attrs: dict[str, Any] = {}
        if "BATH_LAMP" in data:
            attrs["bath_lamp"] = bool(data.get("BATH_LAMP"))
        if self._supports_night and "BATH_NIGHT_LAMP" in data:
            attrs["bath_night_lamp"] = bool(data.get("BATH_NIGHT_LAMP"))
        return attrs

    async def _async_toggle_if_needed(self, currently_on: bool | None, want_on: bool, cmd: str) -> None:
        if currently_on is None:
            if want_on:
                await self.coordinator.async_send_cmd(cmd)
            return
        if currently_on != want_on:
            await self.coordinator.async_send_cmd(cmd)

    async def _async_wait_for_lamp_bits(
        self, previous_lamp: bool | None, previous_night: bool | None
    ) -> None:
        deadline = asyncio.get_running_loop().time() + LAMP_SWITCH_WAIT_SECONDS
        while asyncio.get_running_loop().time() < deadline:
            if self._lamp_on() != previous_lamp or self._night_on() != previous_night:
                return
            await asyncio.sleep(0.05)

    async def _async_select_night(self) -> None:
        lamp_was = self._lamp_on()
        night_was = self._night_on()
        if night_was:
            if lamp_was:
                await self.coordinator.async_send_cmd("BATH_LAMP")
            return
        # Turn the target lamp on first so a night/main switch does not go dark.
        await self.coordinator.async_send_cmd("BATH_NIGHT_LAMP")
        if lamp_was:
            await self._async_wait_for_lamp_bits(lamp_was, night_was)
            if self._lamp_on():
                await self.coordinator.async_send_cmd("BATH_LAMP")

    async def _async_select_main(self) -> None:
        lamp_was = self._lamp_on()
        night_was = self._night_on()
        if lamp_was:
            if night_was:
                await self.coordinator.async_send_cmd("BATH_NIGHT_LAMP")
            return
        await self.coordinator.async_send_cmd("BATH_LAMP")
        if night_was:
            await self._async_wait_for_lamp_bits(lamp_was, night_was)
            if self._night_on():
                await self.coordinator.async_send_cmd("BATH_NIGHT_LAMP")

    async def async_turn_on(self, **kwargs: Any) -> None:
        if self._night_levels:
            brightness = kwargs.get("brightness")
            if brightness is None:
                if self.is_on:
                    return
                await self._async_select_main()
                return
            if int(brightness) <= NIGHT_BRIGHTNESS:
                await self._async_select_night()
            else:
                await self._async_select_main()
            return
        if not self.is_on:
            await self.coordinator.async_send_cmd("BATH_LAMP")
        brightness = kwargs.get("brightness")
        if brightness is None or not self._relative_brightness:
            return
        current = self.brightness or 0
        cmd = "BATH_BRIGHT_PLUS" if brightness > current else "BATH_BRIGHT_MINUS"
        # Protocol only exposes relative brightness steps, not an absolute set command.
        if abs(brightness - current) >= 8:
            await self.coordinator.async_send_cmd(cmd)

    async def async_turn_off(self, **kwargs: Any) -> None:
        if self._night_levels:
            await self._async_toggle_if_needed(self._lamp_on(), False, "BATH_LAMP")
            await self._async_toggle_if_needed(self._night_on(), False, "BATH_NIGHT_LAMP")
            return
        if self.is_on:
            await self.coordinator.async_send_cmd("BATH_LAMP")
