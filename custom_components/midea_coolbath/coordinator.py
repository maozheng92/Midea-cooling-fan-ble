"""Coordinator that tracks 凉霸 advertisements and optional GATT state."""

from __future__ import annotations

import asyncio
import logging
import random
import time
from typing import Any

from homeassistant.components import bluetooth
from homeassistant.components.bluetooth import BluetoothServiceInfoBleak
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .advertiser import AdvertiserError, BlueZAdvertiser
from .const import (
    ADV_STALE_SECONDS,
    CMD_ADV_INTERVAL,
    CONF_DEVICE_MODEL,
    CONF_FUNCTION_DES,
    CONF_IS_V2,
    CONF_PROTOCOL_ADDR,
    DOMAIN,
)
from .protocol import (
    CMD,
    GATT_SERVICE_PREFIX,
    MFG_TX_V1,
    MFG_TX_V2,
    CoolbathAdvertisement,
    build_adv_payload_v1,
    build_adv_payload_v2,
    build_gatt_frame,
    general_cmd_string,
    parse_gatt_notify,
    parse_gatt_status,
    parse_manufacturer_map,
)

_LOGGER = logging.getLogger(__name__)


class CoolbathCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Keep 凉霸 state from BLE advertisements and GATT notifications."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(hass, _LOGGER, name=DOMAIN)
        self.entry = entry
        self.address: str = entry.data["address"]
        self.protocol_addr: str = entry.data[CONF_PROTOCOL_ADDR]
        self.is_v2: bool = bool(entry.data.get(CONF_IS_V2))
        self.device_model: str = str(entry.data.get(CONF_DEVICE_MODEL, ""))
        self.function_des: str = str(entry.data.get(CONF_FUNCTION_DES, ""))
        self.last_adv: CoolbathAdvertisement | None = None
        self.last_seen: float = 0.0
        self.gatt_connected = False
        self._client = None
        self._notify_uuid: str | None = None
        self._write_uuid: str | None = None
        self._service_uuid: str | None = None
        self._unsub = None
        self._advertiser = BlueZAdvertiser()
        self._cmd_lock = asyncio.Lock()
        self.data = {}

    async def async_start(self) -> None:
        self._unsub = bluetooth.async_register_callback(
            self.hass,
            self._async_on_advertisement,
            {"address": self.address, "connectable": False},
            bluetooth.BluetoothScanningMode.ACTIVE,
        )
        service_info = bluetooth.async_last_service_info(self.hass, self.address, connectable=False)
        if service_info is None:
            service_info = bluetooth.async_last_service_info(self.hass, self.address, connectable=True)
        if service_info is not None:
            self._async_on_advertisement(service_info, bluetooth.BluetoothChange.ADVERTISEMENT)
        if self.is_v2 or (self.last_adv and self.last_adv.connect):
            self.hass.async_create_task(self._async_try_gatt())

    async def async_stop(self) -> None:
        if self._unsub:
            self._unsub()
            self._unsub = None
        await self._async_disconnect_gatt()

    @property
    def available(self) -> bool:
        if self.gatt_connected:
            return True
        return (time.monotonic() - self.last_seen) < ADV_STALE_SECONDS

    @callback
    def _async_on_advertisement(
        self,
        service_info: BluetoothServiceInfoBleak,
        change: bluetooth.BluetoothChange,
    ) -> None:
        parsed = parse_manufacturer_map(service_info.manufacturer_data)
        if parsed is None:
            return
        if parsed.addr and parsed.addr != self.protocol_addr:
            # Keep the configured protocol address; still accept matching BLE address.
            if parsed.addr.lower() != self.protocol_addr.lower():
                _LOGGER.debug("Ignoring advertisement with addr %s", parsed.addr)
                return
        self.last_adv = parsed
        self.last_seen = time.monotonic()
        self.device_model = parsed.device_model or self.device_model
        self.function_des = parsed.function_des or self.function_des
        self.is_v2 = parsed.is_v2
        merged = dict(self.data or {})
        merged.update(parsed.state)
        merged["_rssi"] = service_info.rssi
        merged["_connect"] = parsed.connect
        merged["_model"] = parsed.device_model
        merged["_v2"] = parsed.is_v2
        self.async_set_updated_data(merged)

    async def async_send_cmd(self, key: str) -> None:
        if key not in CMD:
            raise ValueError(f"Unknown command {key}")
        async with self._cmd_lock:
            if self.gatt_connected and self._client is not None:
                await self._async_gatt_write(CMD[key])
                return
            await self._async_advertise_cmd(CMD[key])

    async def _async_advertise_cmd(self, opcode: int) -> None:
        is_v2 = self.is_v2
        payload = general_cmd_string([opcode], is_v2=is_v2, is_connected=False)
        end_payload = general_cmd_string([CMD["END"]], is_v2=is_v2, is_connected=False)
        encrypt_index = random.randint(0, 15)
        if is_v2:
            manufacturer_id = MFG_TX_V2
            frame = build_adv_payload_v2(payload, self.protocol_addr, encrypt_index)
            end_frame = build_adv_payload_v2(end_payload, self.protocol_addr, random.randint(0, 15))
        else:
            manufacturer_id = MFG_TX_V1
            frame = build_adv_payload_v1(payload, self.protocol_addr, encrypt_index)
            end_frame = build_adv_payload_v1(end_payload, self.protocol_addr, random.randint(0, 15))
        try:
            await self._advertiser.advertise(manufacturer_id, frame, CMD_ADV_INTERVAL)
            await self._advertiser.advertise(manufacturer_id, end_frame, CMD_ADV_INTERVAL)
        except AdvertiserError:
            _LOGGER.exception("BLE command advertising failed")
            raise

    async def _async_try_gatt(self) -> None:
        try:
            from bleak_retry_connector import establish_connection, BleakClientWithServiceCache
            from homeassistant.components.bluetooth import async_ble_device_from_address
        except ImportError:
            _LOGGER.debug("GATT libraries unavailable")
            return
        device = async_ble_device_from_address(self.hass, self.address, connectable=True)
        if device is None:
            return
        try:
            client = await establish_connection(
                BleakClientWithServiceCache,
                device,
                self.address,
            )
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("GATT connect failed: %s", err)
            return
        self._client = client
        self.gatt_connected = True
        service = None
        notify_char = None
        write_char = None
        for svc in client.services:
            if svc.uuid.lower().startswith(GATT_SERVICE_PREFIX):
                service = svc
                break
        if service is None and client.services.services:
            service = next(iter(client.services.services.values()))
        if service is None:
            await self._async_disconnect_gatt()
            return
        self._service_uuid = service.uuid
        for char in service.characteristics:
            props = set(char.properties)
            if notify_char is None and "notify" in props:
                notify_char = char
            if write_char is None and "write" in props:
                write_char = char
        if notify_char is None or write_char is None:
            _LOGGER.debug("GATT service missing notify/write characteristic")
            await self._async_disconnect_gatt()
            return
        self._notify_uuid = notify_char.uuid
        self._write_uuid = write_char.uuid

        def _on_notify(_handle: int, data: bytearray) -> None:
            decrypted = parse_gatt_notify(bytes(data), self.protocol_addr)
            if not decrypted:
                return
            state = parse_gatt_status(decrypted, self.last_adv)
            if not state:
                return
            merged = dict(self.data or {})
            merged.update(state)
            self.hass.loop.call_soon_threadsafe(self.async_set_updated_data, merged)

        try:
            await client.start_notify(notify_char.uuid, _on_notify)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("GATT notify failed: %s", err)
            await self._async_disconnect_gatt()
            return
        self.async_update_listeners()

    async def _async_gatt_write(self, opcode: int) -> None:
        if self._client is None or self._write_uuid is None:
            await self._async_advertise_cmd(opcode)
            return
        payload = general_cmd_string([opcode], is_v2=self.is_v2, is_connected=True)
        frame = build_gatt_frame(payload, self.protocol_addr, random.randint(0, 15))
        await self._client.write_gatt_char(self._write_uuid, frame, response=True)

    async def _async_disconnect_gatt(self) -> None:
        client = self._client
        self._client = None
        self.gatt_connected = False
        if client is not None:
            try:
                await client.disconnect()
            except Exception:  # noqa: BLE001
                pass

    async def _async_update_data(self) -> dict[str, Any]:
        return self.data or {}
