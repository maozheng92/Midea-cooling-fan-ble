"""Config flow for Midea 凉霸."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components.bluetooth import (
    BluetoothServiceInfoBleak,
    async_discovered_service_info,
)
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_ADDRESS

from .const import (
    CONF_DEVICE_MODEL,
    CONF_FUNCTION_DES,
    CONF_IS_V2,
    CONF_PROTOCOL_ADDR,
    DEFAULT_NAME,
    DOMAIN,
    default_device_name,
)
from .protocol import parse_manufacturer_map


class MideaCoolbathConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Midea 凉霸."""

    VERSION = 1

    def __init__(self) -> None:
        self._discovery: BluetoothServiceInfoBleak | None = None
        self._parsed = None
        self._discovered: dict[str, BluetoothServiceInfoBleak] = {}

    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        parsed = parse_manufacturer_map(discovery_info.manufacturer_data)
        if parsed is None:
            return self.async_abort(reason="not_coolbath")
        await self.async_set_unique_id(discovery_info.address)
        self._abort_if_unique_id_configured()
        self._discovery = discovery_info
        self._parsed = parsed
        self.context["title_placeholders"] = {
            "name": default_device_name(parsed.device_model, parsed.is_v2)
        }
        return await self.async_step_confirm()

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None and self._discovery is not None and self._parsed is not None:
            return self._create_entry(self._discovery, self._parsed)
        parsed = self._parsed
        name = (
            default_device_name(parsed.device_model, parsed.is_v2)
            if parsed is not None
            else DEFAULT_NAME
        )
        return self.async_show_form(
            step_id="confirm",
            description_placeholders={
                "name": name,
                "address": self._discovery.address if self._discovery else "",
            },
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            address = user_input[CONF_ADDRESS]
            discovery = self._discovered[address]
            parsed = parse_manufacturer_map(discovery.manufacturer_data)
            if parsed is None:
                return self.async_abort(reason="not_coolbath")
            await self.async_set_unique_id(address)
            self._abort_if_unique_id_configured()
            return self._create_entry(discovery, parsed)

        current = self._async_current_ids()
        self._discovered = {}
        for discovery in async_discovered_service_info(self.hass, connectable=False):
            if discovery.address in current:
                continue
            parsed = parse_manufacturer_map(discovery.manufacturer_data)
            if parsed is None:
                continue
            self._discovered[discovery.address] = discovery
        for discovery in async_discovered_service_info(self.hass, connectable=True):
            if discovery.address in current or discovery.address in self._discovered:
                continue
            parsed = parse_manufacturer_map(discovery.manufacturer_data)
            if parsed is None:
                continue
            self._discovered[discovery.address] = discovery

        if not self._discovered:
            return self.async_abort(reason="no_devices_found")

        options = {}
        for address, discovery in self._discovered.items():
            parsed = parse_manufacturer_map(discovery.manufacturer_data)
            name = default_device_name(
                parsed.device_model if parsed else "",
                parsed.is_v2 if parsed else False,
            )
            options[address] = f"{name} ({address})"
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_ADDRESS): vol.In(options)}),
        )

    def _create_entry(self, discovery: BluetoothServiceInfoBleak, parsed: Any) -> ConfigFlowResult:
        return self.async_create_entry(
            title=default_device_name(parsed.device_model, parsed.is_v2),
            data={
                CONF_ADDRESS: discovery.address,
                CONF_PROTOCOL_ADDR: parsed.addr,
                CONF_IS_V2: parsed.is_v2,
                CONF_DEVICE_MODEL: parsed.device_model,
                CONF_FUNCTION_DES: parsed.function_des,
            },
        )
