"""BLE advertisement transmitter for Homlux remoter commands.

The mini program sends control frames by advertising as a BLE peripheral.
Home Assistant Bluetooth proxies can scan and GATT-connect, but command
advertising needs a local BlueZ adapter that supports LE advertising.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

_LOGGER = logging.getLogger(__name__)


class AdvertiserError(RuntimeError):
    """Raised when the host cannot emit Homlux command advertisements."""


class BlueZAdvertiser:
    """Register a short-lived BlueZ manufacturer-data advertisement."""

    def __init__(self) -> None:
        self._bus: Any = None
        self._adv_path = "/org/midea_coolbath/advertisement0"
        self._registered = False

    async def _ensure_bus(self) -> Any:
        if self._bus is not None and getattr(self._bus, "connected", True):
            return self._bus
        if self._bus is not None:
            try:
                self._bus.disconnect()
            except Exception:  # noqa: BLE001
                pass
            self._bus = None
            self._registered = False
        try:
            from dbus_fast.aio import MessageBus
            from dbus_fast.constants import BusType
        except ImportError as err:
            raise AdvertiserError("dbus_fast is required to advertise BLE commands") from err
        self._bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
        return self._bus

    async def advertise(self, manufacturer_id: int, payload: bytes, duration: float) -> None:
        bus = await self._ensure_bus()
        adapter = await self._adapter_path(bus)
        await self._register(bus, adapter, manufacturer_id, payload)
        try:
            await asyncio.sleep(duration)
        finally:
            await self._unregister(bus, adapter)

    async def _adapter_path(self, bus: Any) -> str:
        introspection = await bus.introspect("org.bluez", "/")
        root = bus.get_proxy_object("org.bluez", "/", introspection)
        manager = root.get_interface("org.freedesktop.DBus.ObjectManager")
        objects = await manager.call_get_managed_objects()
        for path, interfaces in objects.items():
            if "org.bluez.LEAdvertisingManager1" in interfaces:
                return path
        raise AdvertiserError("No BlueZ adapter with LEAdvertisingManager1 was found")

    async def _register(self, bus: Any, adapter: str, manufacturer_id: int, payload: bytes) -> None:
        from dbus_fast.service import ServiceInterface, method, dbus_property, PropertyAccess
        from dbus_fast import Variant

        advertiser = self

        class Advertisement(ServiceInterface):
            def __init__(self) -> None:
                super().__init__("org.bluez.LEAdvertisement1")
                self._manufacturer_id = manufacturer_id
                self._payload = payload

            @method()
            def Release(self):  # noqa: N802
                advertiser._registered = False

            @dbus_property(access=PropertyAccess.READ)
            def Type(self) -> "s":  # noqa: N802, F821
                return "broadcast"

            @dbus_property(access=PropertyAccess.READ)
            def ManufacturerData(self) -> "a{qv}":  # noqa: N802, F821
                return {self._manufacturer_id: Variant("ay", self._payload)}

        if self._registered:
            await self._unregister(bus, adapter)

        iface = Advertisement()
        bus.export(self._adv_path, iface)
        introspection = await bus.introspect("org.bluez", adapter)
        proxy = bus.get_proxy_object("org.bluez", adapter, introspection)
        manager = proxy.get_interface("org.bluez.LEAdvertisingManager1")
        await manager.call_register_advertisement(self._adv_path, {})
        self._registered = True
        _LOGGER.debug("Advertising manufacturer 0x%04X payload %s", manufacturer_id, payload.hex())

    async def _unregister(self, bus: Any, adapter: str) -> None:
        if not self._registered:
            try:
                bus.unexport(self._adv_path)
            except Exception:  # noqa: BLE001
                pass
            return
        try:
            introspection = await bus.introspect("org.bluez", adapter)
            proxy = bus.get_proxy_object("org.bluez", adapter, introspection)
            manager = proxy.get_interface("org.bluez.LEAdvertisingManager1")
            await manager.call_unregister_advertisement(self._adv_path)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Unregister advertisement failed: %s", err)
        try:
            bus.unexport(self._adv_path)
        except Exception:  # noqa: BLE001
            pass
        self._registered = False
