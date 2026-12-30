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
    GATT_HOLD_SECONDS,
    GATT_REDISCOVER_SECONDS,
    GATT_REMOTE_SYNC_SECONDS,
    GATT_SETTLE_SECONDS,
)
from .capabilities import brightness_supported, get_fun_support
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
        self._read_uuid: str | None = None
        self._service_uuid: str | None = None
        self._unsub = None
        self._unsub_adv = None
        self._advertiser = BlueZAdvertiser()
        self._cmd_lock = asyncio.Lock()
        self._gatt_lock = asyncio.Lock()
        self._gatt_connecting = False
        self._gatt_hold_task: asyncio.Task[None] | None = None
        self.data = {}

    @property
    def capabilities(self) -> dict[str, bool]:
        return get_fun_support(self.function_des, self.device_model)

    @property
    def supports_brightness(self) -> bool:
        return brightness_supported(self.device_model, self.is_v2, self.function_des)

    async def async_start(self) -> None:
        # async_register_callback skips identical advertisements. An idle 凉霸
        # repeats the same status packet, so last_seen would go stale and every
        # entity would become unavailable until the state changed again.
        register_every = getattr(bluetooth, "async_register_advertisement_callback", None)
        if register_every is not None:
            self._unsub_adv = register_every(
                self.hass,
                self._async_on_every_advertisement,
                self.address,
            )
        else:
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

    async def async_stop(self) -> None:
        if self._unsub_adv:
            self._unsub_adv()
            self._unsub_adv = None
        if self._unsub:
            self._unsub()
            self._unsub = None
        self._cancel_gatt_hold()
        await self._async_disconnect_gatt()

    @property
    def available(self) -> bool:
        if self.gatt_connected:
            return True
        return (time.monotonic() - self.last_seen) < ADV_STALE_SECONDS

    @callback
    def _async_on_every_advertisement(self, service_info: BluetoothServiceInfoBleak) -> None:
        """Handle every advertisement, including repeats of the same status packet."""
        self._async_on_advertisement(service_info, bluetooth.BluetoothChange.ADVERTISEMENT)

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
        was_available = self.available
        previous_raw = self.last_adv.raw_hex if self.last_adv is not None else None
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
        if previous_raw != parsed.raw_hex or not self.data:
            self.async_set_updated_data(merged)
        elif not was_available:
            self.async_update_listeners()

    async def async_send_cmd(self, key: str) -> None:
        if key not in CMD:
            raise ValueError(f"Unknown command {key}")
        async with self._cmd_lock:
            self._cancel_gatt_hold()
            # GATT writes are what actually move this device from Home Assistant,
            # including through a Bluetooth proxy. Keep the link for a few
            # seconds so the next command can reuse it. After idle, disconnect
            # long enough for the physical remote to sync, then hold again.
            if await self._async_gatt_command(CMD[key]):
                return
            await self._async_advertise_cmd(CMD[key])

    def _cancel_gatt_hold(self) -> None:
        task = self._gatt_hold_task
        self._gatt_hold_task = None
        if task is not None and not task.done():
            task.cancel()

    def _schedule_gatt_hold(self) -> None:
        self._cancel_gatt_hold()
        if GATT_HOLD_SECONDS <= 0:
            return
        create_task = getattr(self.hass, "async_create_task", None)
        if create_task is not None:
            self._gatt_hold_task = create_task(self._async_gatt_hold())
        else:
            self._gatt_hold_task = asyncio.get_running_loop().create_task(self._async_gatt_hold())

    async def _async_gatt_hold(self) -> None:
        try:
            while GATT_HOLD_SECONDS > 0:
                await asyncio.sleep(GATT_HOLD_SECONDS)
                async with self._cmd_lock:
                    await self._async_disconnect_gatt()
                if GATT_REMOTE_SYNC_SECONDS > 0:
                    await asyncio.sleep(GATT_REMOTE_SYNC_SECONDS)
                async with self._cmd_lock:
                    try:
                        await self._async_try_gatt()
                    except asyncio.CancelledError:
                        await self._async_disconnect_gatt()
                        raise
                    if not (self.gatt_connected or self._client is not None):
                        return
        except asyncio.CancelledError:
            return

    async def _async_gatt_command(self, opcode: int) -> bool:
        """Send one command over GATT and keep the link for the next command."""
        await self._async_try_gatt()
        wrote = False
        try:
            wrote = await self._async_gatt_write(opcode)
            if wrote and GATT_SETTLE_SECONDS > 0:
                await asyncio.sleep(GATT_SETTLE_SECONDS)
        finally:
            if wrote and (self.gatt_connected or self._client is not None):
                if GATT_HOLD_SECONDS > 0:
                    self._schedule_gatt_hold()
                else:
                    await self._async_disconnect_gatt()
            elif self.gatt_connected or self._client is not None:
                await self._async_disconnect_gatt()
        return wrote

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
        except AdvertiserError:
            _LOGGER.debug("BLE command advertising failed")
            raise
        except Exception as err:  # noqa: BLE001
            raise AdvertiserError("BLE command advertising failed") from err
        try:
            await self._advertiser.advertise(manufacturer_id, end_frame, CMD_ADV_INTERVAL)
        except Exception as err:  # noqa: BLE001
            # The toggle command is already on air; do not send it again over GATT.
            _LOGGER.debug("BLE END advertisement failed after command was sent: %s", err)

    def _client_is_connected(self, client: Any) -> bool:
        if client is None:
            return False
        connected = getattr(client, "is_connected", True)
        if callable(connected):
            connected = connected()
        return bool(connected)

    def _discovered_services(self, client: Any) -> Any | None:
        """Return discovered GATT services, or None if the client is not ready."""
        if not self._client_is_connected(client):
            return None
        try:
            services = client.services
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("GATT services unavailable: %s", err)
            return None
        return services or None

    async def _async_ensure_discovered_services(self, client: Any) -> Any | None:
        """Wait until service discovery has completed on a connected client."""
        services = self._discovered_services(client)
        if services is not None:
            return services
        if not self._client_is_connected(client):
            return None
        getter = getattr(client, "get_services", None)
        if getter is None:
            return None
        try:
            services = await getter()
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("GATT service discovery failed: %s", err)
            return None
        return services or self._discovered_services(client)

    def _gatt_characteristics_from_services(self, services: Any) -> dict[str, str | None] | None:
        """Pick notify/write/read UUIDs from discovered services."""
        service = None
        for svc in services:
            uuid = str(getattr(svc, "uuid", "")).lower()
            if uuid.startswith(GATT_SERVICE_PREFIX):
                service = svc
                break
        if service is None:
            service_map = getattr(services, "services", None)
            if service_map:
                service = next(iter(service_map.values()))
            else:
                try:
                    service = next(iter(services))
                except StopIteration:
                    service = None
        if service is None:
            return None
        notify_char = None
        write_char = None
        read_char = None
        for char in service.characteristics:
            props = set(char.properties)
            if notify_char is None and "notify" in props:
                notify_char = char
            if write_char is None and "write" in props:
                write_char = char
            if read_char is None and "read" in props:
                read_char = char
        if notify_char is None or write_char is None:
            _LOGGER.debug("GATT service missing notify/write characteristic")
            return None
        return {
            "service": service.uuid,
            "notify": notify_char.uuid,
            "write": write_char.uuid,
            "read": read_char.uuid if read_char is not None else None,
        }

    def _apply_gatt_characteristics(self, chars: dict[str, str | None]) -> None:
        self._service_uuid = chars["service"]
        self._notify_uuid = chars["notify"]
        self._write_uuid = chars["write"]
        self._read_uuid = chars["read"]

    def _gatt_ready_for_io(self) -> bool:
        client = self._client
        if (
            not self.gatt_connected
            or client is None
            or self._write_uuid is None
            or self._notify_uuid is None
        ):
            return False
        return self._discovered_services(client) is not None

    async def _async_prepare_gatt_io(self) -> bool:
        """Make sure the current client is connected and discovery has finished."""
        if self._gatt_ready_for_io():
            return True
        if self._gatt_connecting:
            return False
        client = self._client
        if client is None or not self._client_is_connected(client):
            if self.gatt_connected or client is not None or self._write_uuid is not None:
                await self._async_disconnect_gatt()
            return False
        services = await self._async_ensure_discovered_services(client)
        chars = self._gatt_characteristics_from_services(services) if services is not None else None
        if chars is None:
            await self._async_disconnect_gatt()
            return False
        self._apply_gatt_characteristics(chars)
        self.gatt_connected = True
        return self._gatt_ready_for_io()

    def _on_gatt_disconnect(self, client: Any) -> None:
        loop = getattr(self.hass, "loop", None)
        if loop is None:
            self._async_mark_gatt_disconnected(client)
            return
        loop.call_soon_threadsafe(self._async_mark_gatt_disconnected, client)

    @callback
    def _async_mark_gatt_disconnected(self, client: Any) -> None:
        if client is not self._client:
            return
        self._clear_gatt_state()
        self.async_update_listeners()

    def _clear_gatt_state(self) -> None:
        self._client = None
        self.gatt_connected = False
        self._notify_uuid = None
        self._write_uuid = None
        self._read_uuid = None
        self._service_uuid = None

    async def _async_try_gatt(self) -> None:
        if self._gatt_connecting or self._gatt_ready_for_io():
            return
        async with self._gatt_lock:
            if self._gatt_ready_for_io():
                return
            self._gatt_connecting = True
            try:
                await self._async_connect_gatt()
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug("GATT setup failed: %s", err)
                await self._async_disconnect_gatt()
            finally:
                self._gatt_connecting = False

    async def _async_connect_gatt(self) -> None:
        try:
            from bleak_retry_connector import establish_connection, BleakClientWithServiceCache
            from homeassistant.components.bluetooth import async_ble_device_from_address
        except ImportError:
            _LOGGER.debug("GATT libraries unavailable")
            return
        device = await self._async_resolve_ble_device(async_ble_device_from_address)
        if device is None:
            _LOGGER.debug("No connectable BLEDevice for %s after idle rediscovery", self.address)
            return
        try:
            client = await establish_connection(
                BleakClientWithServiceCache,
                device,
                self.address,
                disconnected_callback=self._on_gatt_disconnect,
            )
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("GATT connect failed: %s", err)
            return
        if not self._client_is_connected(client):
            await self._async_close_client(client)
            return
        services = await self._async_ensure_discovered_services(client)
        chars = self._gatt_characteristics_from_services(services) if services is not None else None
        if chars is None:
            _LOGGER.debug("GATT service discovery did not yield notify/write characteristics")
            await self._async_close_client(client)
            self._clear_gatt_state()
            return

        def _on_notify(_handle: int, data: bytearray) -> None:
            decrypted = parse_gatt_notify(bytes(data), self.protocol_addr)
            if not decrypted:
                return
            function_des = self.function_des
            is_v2 = self.is_v2
            if self.last_adv is not None:
                function_des = self.last_adv.function_des or function_des
                is_v2 = self.last_adv.is_v2 or is_v2
            state = parse_gatt_status(
                decrypted,
                self.last_adv,
                is_v2=is_v2,
                function_des=function_des,
            )
            if not state:
                return
            merged = dict(self.data or {})
            merged.update(state)
            self.hass.loop.call_soon_threadsafe(self.async_set_updated_data, merged)

        try:
            await client.start_notify(chars["notify"], _on_notify)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("GATT notify failed: %s", err)
            await self._async_close_client(client)
            self._clear_gatt_state()
            return
        if not self._client_is_connected(client) or self._discovered_services(client) is None:
            await self._async_close_client(client)
            self._clear_gatt_state()
            return
        self._apply_gatt_characteristics(chars)
        self._client = client
        self.gatt_connected = True
        self.async_update_listeners()

    async def _async_gatt_write(self, opcode: int) -> bool:
        """Write a GATT command. Return True only after a completed write."""
        if not await self._async_prepare_gatt_io():
            return False
        client = self._client
        write_uuid = self._write_uuid
        if client is None or write_uuid is None or self._discovered_services(client) is None:
            return False
        payload = general_cmd_string([opcode], is_v2=self.is_v2, is_connected=True)
        frame = build_gatt_frame(payload, self.protocol_addr, random.randint(0, 15))
        try:
            await client.write_gatt_char(write_uuid, frame, response=True)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("GATT write failed: %s", err)
            await self._async_disconnect_gatt()
            return False
        return True

    async def _async_gatt_read(self, uuid: str | None = None) -> bytes | None:
        """Read a GATT characteristic only after discovery has completed."""
        if not await self._async_prepare_gatt_io():
            return None
        client = self._client
        read_uuid = uuid or self._read_uuid
        if client is None or read_uuid is None or self._discovered_services(client) is None:
            return None
        try:
            return bytes(await client.read_gatt_char(read_uuid))
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("GATT read failed: %s", err)
            await self._async_disconnect_gatt()
            return None

    async def _async_close_client(self, client: Any) -> None:
        if client is None:
            return
        try:
            await client.disconnect()
        except Exception:  # noqa: BLE001
            pass

    async def _async_resolve_ble_device(self, lookup: Any) -> Any | None:
        """Return a connectable BLEDevice, waiting for a fresh advertisement if needed."""
        device = lookup(self.hass, self.address, connectable=True)
        if device is not None:
            return device
        request_scan = getattr(bluetooth, "async_request_active_scan", None)
        if request_scan is not None:
            try:
                await request_scan(self.hass, duration=GATT_REDISCOVER_SECONDS)
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug("Active scan before GATT connect failed: %s", err)
        device = lookup(self.hass, self.address, connectable=True)
        if device is not None:
            return device
        process_advertisements = getattr(bluetooth, "async_process_advertisements", None)
        scanning_mode = getattr(bluetooth, "BluetoothScanningMode", None)
        if process_advertisements is None or scanning_mode is None:
            return None
        try:
            await process_advertisements(
                self.hass,
                lambda _info: True,
                {"address": self.address, "connectable": False},
                scanning_mode.ACTIVE,
                GATT_REDISCOVER_SECONDS,
            )
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Waiting for advertisement before GATT connect failed: %s", err)
        return lookup(self.hass, self.address, connectable=True)

    def _async_clear_advertisement_history(self) -> None:
        clear_history = getattr(bluetooth, "async_clear_advertisement_history", None)
        if clear_history is None:
            return
        try:
            clear_history(self.hass, self.address)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Clearing advertisement history failed: %s", err)

    async def _async_disconnect_gatt(self) -> None:
        client = self._client
        self._clear_gatt_state()
        await self._async_close_client(client)
        # After a GATT session the next status packet is often identical to the
        # last one. Clear history so Home Assistant delivers that advertisement.
        self._async_clear_advertisement_history()

    async def _async_update_data(self) -> dict[str, Any]:
        return self.data or {}
