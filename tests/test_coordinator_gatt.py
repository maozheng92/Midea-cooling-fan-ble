"""GATT readiness tests: writes must wait for service discovery."""

from __future__ import annotations

import asyncio
import sys
import types
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class BleakError(Exception):
    """Stand-in for bleak.exc.BleakError."""


def _install_homeassistant_stubs() -> None:
    if "homeassistant.helpers.update_coordinator" in sys.modules:
        return

    ha = types.ModuleType("homeassistant")
    components = types.ModuleType("homeassistant.components")
    bluetooth = types.ModuleType("homeassistant.components.bluetooth")
    config_entries = types.ModuleType("homeassistant.config_entries")
    core = types.ModuleType("homeassistant.core")
    helpers = types.ModuleType("homeassistant.helpers")
    update_coordinator = types.ModuleType("homeassistant.helpers.update_coordinator")

    class BluetoothServiceInfoBleak:
        def __init__(self, manufacturer_data: dict[int, bytes], rssi: int = -50) -> None:
            self.manufacturer_data = manufacturer_data
            self.rssi = rssi

    class BluetoothChange:
        ADVERTISEMENT = "advertisement"

    class BluetoothScanningMode:
        ACTIVE = "active"

    bluetooth.BluetoothServiceInfoBleak = BluetoothServiceInfoBleak
    bluetooth.BluetoothChange = BluetoothChange
    bluetooth.BluetoothScanningMode = BluetoothScanningMode
    bluetooth.async_register_callback = lambda *args, **kwargs: (lambda: None)
    bluetooth.async_register_advertisement_callback = lambda *args, **kwargs: (lambda: None)
    bluetooth.async_last_service_info = lambda *args, **kwargs: None
    bluetooth.async_ble_device_from_address = lambda *args, **kwargs: None
    bluetooth.async_clear_advertisement_history = lambda *args, **kwargs: None

    class ConfigEntry:
        def __init__(self) -> None:
            self.entry_id = "test"
            self.title = "凉霸"
            self.data = {
                "address": "AA:BB:CC:DD:EE:FF",
                "protocol_addr": "7da849700000",
                "is_v2": True,
                "device_model": "0",
                "function_des": "",
            }

    def callback(func):
        return func

    class HomeAssistant:
        pass

    class DataUpdateCoordinator:
        def __class_getitem__(cls, _item):
            return cls

        def __init__(self, hass, logger, name=None) -> None:
            self.hass = hass
            self.logger = logger
            self.name = name
            self.data = None

        def async_set_updated_data(self, data) -> None:
            self.data = data

        def async_update_listeners(self) -> None:
            return None

    config_entries.ConfigEntry = ConfigEntry
    core.HomeAssistant = HomeAssistant
    core.callback = callback
    update_coordinator.DataUpdateCoordinator = DataUpdateCoordinator

    sys.modules["homeassistant"] = ha
    sys.modules["homeassistant.components"] = components
    sys.modules["homeassistant.components.bluetooth"] = bluetooth
    sys.modules["homeassistant.config_entries"] = config_entries
    sys.modules["homeassistant.core"] = core
    sys.modules["homeassistant.helpers"] = helpers
    sys.modules["homeassistant.helpers.update_coordinator"] = update_coordinator


_install_homeassistant_stubs()
_bluetooth = sys.modules["homeassistant.components.bluetooth"]
if not hasattr(_bluetooth, "async_register_advertisement_callback"):
    _bluetooth.async_register_advertisement_callback = lambda *args, **kwargs: (lambda: None)
if not hasattr(_bluetooth, "async_clear_advertisement_history"):
    _bluetooth.async_clear_advertisement_history = lambda *args, **kwargs: None

import time  # noqa: E402

from custom_components.midea_coolbath.advertiser import AdvertiserError  # noqa: E402
from custom_components.midea_coolbath.const import ADV_STALE_SECONDS  # noqa: E402
from custom_components.midea_coolbath.coordinator import CoolbathCoordinator  # noqa: E402
from custom_components.midea_coolbath.protocol import xor_codec  # noqa: E402
from homeassistant.components.bluetooth import BluetoothServiceInfoBleak  # noqa: E402
from homeassistant.config_entries import ConfigEntry  # noqa: E402


class FakeHass:
    def __init__(self) -> None:
        self.tasks: list[asyncio.Task[Any]] = []

    @property
    def loop(self):
        return asyncio.get_running_loop()

    def async_create_task(self, coro):
        task = asyncio.get_running_loop().create_task(coro)
        self.tasks.append(task)
        return task


class FakeChar:
    def __init__(self, uuid: str, properties: list[str]) -> None:
        self.uuid = uuid
        self.properties = properties


class FakeService:
    def __init__(self, uuid: str, characteristics: list[FakeChar]) -> None:
        self.uuid = uuid
        self.characteristics = characteristics


class FakeServices:
    def __init__(self, services: list[FakeService]) -> None:
        self._services = services
        self.services = {svc.uuid: svc for svc in services}

    def __iter__(self):
        return iter(self._services)

    def __bool__(self) -> bool:
        return bool(self._services)


WRITE_UUID = "0000aaab-0000-1000-8000-00805f9b34fb"
NOTIFY_UUID = "0000aaac-0000-1000-8000-00805f9b34fb"
READ_UUID = "0000aaad-0000-1000-8000-00805f9b34fb"
SERVICE_UUID = "0000aaaa-0000-1000-8000-00805f9b34fb"


def _discovered_services() -> FakeServices:
    return FakeServices(
        [
            FakeService(
                SERVICE_UUID,
                [
                    FakeChar(NOTIFY_UUID, ["notify"]),
                    FakeChar(WRITE_UUID, ["write"]),
                    FakeChar(READ_UUID, ["read"]),
                ],
            )
        ]
    )


class UndiscoveredClient:
    """Connected bleak client whose services have not been discovered."""

    def __init__(self) -> None:
        self.is_connected = True
        self.writes: list[tuple[Any, ...]] = []
        self.reads: list[str] = []
        self.notify_started = False

    @property
    def services(self):
        raise BleakError("Service Discovery has not been performed yet")

    async def get_services(self):
        raise BleakError("Service Discovery has not been performed yet")

    async def write_gatt_char(self, uuid, data, response=True):
        # Match bleak: write_gatt_char resolves the characteristic via client.services.
        _ = self.services
        self.writes.append((uuid, data, response))

    async def read_gatt_char(self, uuid):
        _ = self.services
        self.reads.append(uuid)
        return b""

    async def start_notify(self, uuid, callback):
        _ = self.services
        self.notify_started = True
        self.notify_callback = callback

    async def disconnect(self):
        self.is_connected = False


class DiscoveredClient:
    def __init__(self) -> None:
        self.is_connected = True
        self.writes: list[tuple[Any, ...]] = []
        self.reads: list[str] = []
        self.notify_started = False
        self.notify_callback = None
        self._services = _discovered_services()

    @property
    def services(self):
        if not self.is_connected:
            raise BleakError("Service Discovery has not been performed yet")
        return self._services

    async def get_services(self):
        return self.services

    async def write_gatt_char(self, uuid, data, response=True):
        _ = self.services
        self.writes.append((uuid, bytes(data), response))

    async def read_gatt_char(self, uuid):
        _ = self.services
        self.reads.append(uuid)
        return b"\x01"

    async def start_notify(self, uuid, callback):
        _ = self.services
        self.notify_started = True
        self.notify_callback = callback

    async def disconnect(self):
        self.is_connected = False


@pytest.fixture
async def coordinator() -> CoolbathCoordinator:
    hass = FakeHass()
    coord = CoolbathCoordinator(hass, ConfigEntry())
    coord._async_advertise_cmd = AsyncMock()  # type: ignore[method-assign]
    yield coord
    pending = [task for task in hass.tasks if not task.done()]
    for task in pending:
        task.cancel()
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)


@pytest.mark.asyncio
async def test_write_before_discovery_does_not_call_write_gatt_char(coordinator: CoolbathCoordinator):
    client = UndiscoveredClient()
    coordinator._client = client
    coordinator.gatt_connected = True
    coordinator._write_uuid = WRITE_UUID
    coordinator._notify_uuid = NOTIFY_UUID

    await coordinator.async_send_cmd("BATH_LAMP")

    assert client.writes == []
    coordinator._async_advertise_cmd.assert_awaited()
    assert coordinator.gatt_connected is False
    assert coordinator._client is None


@pytest.mark.asyncio
async def test_read_before_discovery_does_not_call_read_gatt_char(coordinator: CoolbathCoordinator):
    client = UndiscoveredClient()
    coordinator._client = client
    coordinator.gatt_connected = True
    coordinator._write_uuid = WRITE_UUID
    coordinator._notify_uuid = NOTIFY_UUID
    coordinator._read_uuid = READ_UUID

    result = await coordinator._async_gatt_read()

    assert result is None
    assert client.reads == []


@pytest.mark.asyncio
async def test_try_gatt_does_not_publish_client_before_discovery(
    coordinator: CoolbathCoordinator, monkeypatch: pytest.MonkeyPatch
):
    client = UndiscoveredClient()
    bluetooth = sys.modules["homeassistant.components.bluetooth"]
    monkeypatch.setattr(bluetooth, "async_ble_device_from_address", lambda *args, **kwargs: object())

    retry = types.ModuleType("bleak_retry_connector")

    async def establish_connection(*_args, **_kwargs):
        return client

    retry.establish_connection = establish_connection
    retry.BleakClientWithServiceCache = object
    monkeypatch.setitem(sys.modules, "bleak_retry_connector", retry)

    await coordinator._async_try_gatt()

    assert coordinator.gatt_connected is False
    assert coordinator._client is None
    assert coordinator._write_uuid is None
    assert client.writes == []
    assert client.notify_started is False


@pytest.mark.asyncio
async def test_try_gatt_binds_write_uuid_from_discovered_services(
    coordinator: CoolbathCoordinator, monkeypatch: pytest.MonkeyPatch
):
    client = DiscoveredClient()
    bluetooth = sys.modules["homeassistant.components.bluetooth"]
    monkeypatch.setattr(bluetooth, "async_ble_device_from_address", lambda *args, **kwargs: object())

    retry = types.ModuleType("bleak_retry_connector")

    async def establish_connection(*_args, **_kwargs):
        return client

    retry.establish_connection = establish_connection
    retry.BleakClientWithServiceCache = object
    monkeypatch.setitem(sys.modules, "bleak_retry_connector", retry)

    await coordinator._async_try_gatt()

    assert coordinator.gatt_connected is True
    assert coordinator._client is client
    assert coordinator._write_uuid == WRITE_UUID
    assert coordinator._notify_uuid == NOTIFY_UUID
    assert client.notify_started is True

    monkeypatch.setattr(
        "custom_components.midea_coolbath.coordinator.GATT_SETTLE_SECONDS", 0
    )
    monkeypatch.setattr(
        "custom_components.midea_coolbath.coordinator.GATT_HOLD_SECONDS", 0
    )
    await coordinator.async_send_cmd("BATH_LAMP")
    assert len(client.writes) == 1
    assert client.writes[0][0] == WRITE_UUID
    coordinator._async_advertise_cmd.assert_not_awaited()
    assert coordinator.gatt_connected is False
    assert coordinator._client is None
    assert client.is_connected is False


@pytest.mark.asyncio
async def test_advertisement_status_still_updates_when_gatt_is_not_ready(
    coordinator: CoolbathCoordinator,
):
    # bleak manufacturer_data excludes the 2-byte company ID; V2 body starts at 0x81.
    body = bytes.fromhex("8151117da849700000000132018200195001020503")
    info = BluetoothServiceInfoBleak({0x06A8: body}, rssi=-40)
    coordinator._async_on_advertisement(info, "advertisement")

    assert coordinator.data["BATH_LAMP"] is True
    assert coordinator.data["BATH_SWING"] is True
    assert coordinator.data["_rssi"] == -40
    assert coordinator.available is True


def _gatt_notify_frame(plaintext_hex: str, addr: str, encrypt_index: int = 3) -> bytes:
    encrypted = xor_codec(plaintext_hex, addr, encrypt_index)
    frame = bytearray([0, (encrypt_index & 0x0F) << 4])
    frame.extend(encrypted)
    frame[0] = len(frame) - 1
    return bytes(frame)


@pytest.mark.asyncio
async def test_advertisement_swing_on_and_off_updates_status(
    coordinator: CoolbathCoordinator,
):
    swing_on = bytes.fromhex("8151117da849700000220132018200195001020503")
    swing_off = bytes.fromhex("8151117da849700000220132018200194001020503")
    coordinator._async_on_advertisement(
        BluetoothServiceInfoBleak({0x06A8: swing_on}, rssi=-40), "advertisement"
    )
    assert coordinator.data["BATH_SWING"] is True
    coordinator._async_on_advertisement(
        BluetoothServiceInfoBleak({0x06A8: swing_off}, rssi=-41), "advertisement"
    )
    assert coordinator.data["BATH_SWING"] is False


@pytest.mark.asyncio
async def test_gatt_notify_updates_swing_before_any_advertisement(
    coordinator: CoolbathCoordinator, monkeypatch: pytest.MonkeyPatch
):
    coordinator.function_des = "22"
    coordinator.is_v2 = True
    coordinator.last_adv = None
    client = DiscoveredClient()
    bluetooth = sys.modules["homeassistant.components.bluetooth"]
    monkeypatch.setattr(bluetooth, "async_ble_device_from_address", lambda *args, **kwargs: object())

    retry = types.ModuleType("bleak_retry_connector")

    async def establish_connection(*_args, **_kwargs):
        return client

    retry.establish_connection = establish_connection
    retry.BleakClientWithServiceCache = object
    monkeypatch.setitem(sys.modules, "bleak_retry_connector", retry)

    await coordinator._async_try_gatt()
    assert client.notify_callback is not None

    payload_on = "220132018200195001020503"
    client.notify_callback(0, bytearray(_gatt_notify_frame(payload_on, coordinator.protocol_addr)))
    await asyncio.sleep(0)
    assert coordinator.data["BATH_SWING"] is True

    payload_off = "220132018200194001020503"
    client.notify_callback(0, bytearray(_gatt_notify_frame(payload_off, coordinator.protocol_addr)))
    await asyncio.sleep(0)
    assert coordinator.data["BATH_SWING"] is False


@pytest.mark.asyncio
async def test_advertisement_does_not_open_gatt(coordinator: CoolbathCoordinator):
    coordinator._async_try_gatt = AsyncMock()  # type: ignore[method-assign]
    body = bytes.fromhex("8151117da849700000000132018200195001020503")
    coordinator._async_on_advertisement(
        BluetoothServiceInfoBleak({0x06A8: body}, rssi=-40), "advertisement"
    )
    await asyncio.sleep(0)
    coordinator._async_try_gatt.assert_not_awaited()
    assert coordinator.gatt_connected is False


@pytest.mark.asyncio
async def test_gatt_command_writes_then_disconnects(
    coordinator: CoolbathCoordinator, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(
        "custom_components.midea_coolbath.coordinator.GATT_SETTLE_SECONDS", 0
    )
    monkeypatch.setattr(
        "custom_components.midea_coolbath.coordinator.GATT_HOLD_SECONDS", 0
    )
    client = DiscoveredClient()
    bluetooth = sys.modules["homeassistant.components.bluetooth"]
    monkeypatch.setattr(bluetooth, "async_ble_device_from_address", lambda *args, **kwargs: object())

    retry = types.ModuleType("bleak_retry_connector")

    async def establish_connection(*_args, **_kwargs):
        return client

    retry.establish_connection = establish_connection
    retry.BleakClientWithServiceCache = object
    monkeypatch.setitem(sys.modules, "bleak_retry_connector", retry)

    await coordinator.async_send_cmd("BATH_LAMP")

    assert len(client.writes) == 1
    assert client.writes[0][0] == WRITE_UUID
    coordinator._async_advertise_cmd.assert_not_awaited()
    assert coordinator.gatt_connected is False
    assert coordinator._client is None
    assert client.is_connected is False


@pytest.mark.asyncio
async def test_end_advertisement_failure_does_not_resend_over_gatt(
    coordinator: CoolbathCoordinator,
):
    coordinator._async_advertise_cmd = CoolbathCoordinator._async_advertise_cmd.__get__(
        coordinator, CoolbathCoordinator
    )
    calls: list[bytes] = []

    async def advertise(_manufacturer_id: int, payload: bytes, _duration: float) -> None:
        calls.append(payload)
        if len(calls) == 2:
            raise RuntimeError("END frame failed")

    coordinator._advertiser.advertise = advertise  # type: ignore[method-assign]
    coordinator._async_gatt_command = AsyncMock(return_value=False)  # type: ignore[method-assign]

    await coordinator.async_send_cmd("BATH_LAMP")

    assert len(calls) == 2
    coordinator._async_gatt_command.assert_awaited()


IDLE_STATUS = bytes.fromhex("8151117da849700000000132018200195001020503")


@pytest.mark.asyncio
async def test_identical_idle_advertisement_keeps_device_available(
    coordinator: CoolbathCoordinator,
):
    info = BluetoothServiceInfoBleak({0x06A8: IDLE_STATUS}, rssi=-40)
    coordinator._async_on_every_advertisement(info)
    assert coordinator.available is True

    coordinator.last_seen = time.monotonic() - (ADV_STALE_SECONDS + 1)
    assert coordinator.available is False

    updates: list[str] = []
    coordinator.async_update_listeners = lambda: updates.append("available")  # type: ignore[method-assign]
    coordinator._async_on_every_advertisement(info)

    assert coordinator.available is True
    assert coordinator.data["BATH_LAMP"] is True
    assert updates == ["available"]


@pytest.mark.asyncio
async def test_async_start_listens_for_repeated_advertisements(
    coordinator: CoolbathCoordinator, monkeypatch: pytest.MonkeyPatch
):
    bluetooth = sys.modules["homeassistant.components.bluetooth"]
    registered: dict[str, Any] = {}

    def register_every(_hass, callback, address):
        registered["callback"] = callback
        registered["address"] = address
        return lambda: registered.update({"cancelled": True})

    monkeypatch.setattr(bluetooth, "async_register_advertisement_callback", register_every)
    monkeypatch.setattr(
        bluetooth,
        "async_register_callback",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("changed-only callback")),
    )

    await coordinator.async_start()

    assert registered["address"] == coordinator.address
    registered["callback"](BluetoothServiceInfoBleak({0x06A8: IDLE_STATUS}, rssi=-42))
    assert coordinator.available is True
    assert coordinator.data["_rssi"] == -42

    await coordinator.async_stop()
    assert registered.get("cancelled") is True


@pytest.mark.asyncio
async def test_gatt_connect_rediscovers_device_after_idle(
    coordinator: CoolbathCoordinator, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(
        "custom_components.midea_coolbath.coordinator.GATT_SETTLE_SECONDS", 0
    )
    client = DiscoveredClient()
    bluetooth = sys.modules["homeassistant.components.bluetooth"]
    lookups = {"count": 0}

    def lookup(*_args, **_kwargs):
        lookups["count"] += 1
        if lookups["count"] == 1:
            return None
        return object()

    async def active_scan(_hass, duration=None):
        assert duration == 8.0

    monkeypatch.setattr(bluetooth, "async_ble_device_from_address", lookup)
    monkeypatch.setattr(bluetooth, "async_request_active_scan", active_scan, raising=False)

    retry = types.ModuleType("bleak_retry_connector")

    async def establish_connection(*_args, **_kwargs):
        return client

    retry.establish_connection = establish_connection
    retry.BleakClientWithServiceCache = object
    monkeypatch.setitem(sys.modules, "bleak_retry_connector", retry)

    await coordinator.async_send_cmd("BATH_LAMP")

    assert lookups["count"] >= 2
    assert len(client.writes) == 1
    coordinator._async_advertise_cmd.assert_not_awaited()


@pytest.mark.asyncio
async def test_second_gatt_command_reuses_held_connection(
    coordinator: CoolbathCoordinator, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(
        "custom_components.midea_coolbath.coordinator.GATT_SETTLE_SECONDS", 0
    )
    monkeypatch.setattr(
        "custom_components.midea_coolbath.coordinator.GATT_HOLD_SECONDS", 5.0
    )
    client = DiscoveredClient()
    bluetooth = sys.modules["homeassistant.components.bluetooth"]
    connects = {"count": 0}
    monkeypatch.setattr(bluetooth, "async_ble_device_from_address", lambda *args, **kwargs: object())

    retry = types.ModuleType("bleak_retry_connector")

    async def establish_connection(*_args, **_kwargs):
        connects["count"] += 1
        return client

    retry.establish_connection = establish_connection
    retry.BleakClientWithServiceCache = object
    monkeypatch.setitem(sys.modules, "bleak_retry_connector", retry)

    await coordinator.async_send_cmd("BATH_LAMP")
    assert coordinator.gatt_connected is True
    assert client.is_connected is True
    assert connects["count"] == 1

    await coordinator.async_send_cmd("BATH_SWING")
    assert connects["count"] == 1
    assert len(client.writes) == 2
    assert coordinator.gatt_connected is True
    coordinator._async_advertise_cmd.assert_not_awaited()

    await coordinator.async_stop()
    assert coordinator.gatt_connected is False
    assert client.is_connected is False


@pytest.mark.asyncio
async def test_held_gatt_connection_disconnects_after_idle(
    coordinator: CoolbathCoordinator, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(
        "custom_components.midea_coolbath.coordinator.GATT_SETTLE_SECONDS", 0
    )
    monkeypatch.setattr(
        "custom_components.midea_coolbath.coordinator.GATT_HOLD_SECONDS", 0.05
    )
    client = DiscoveredClient()
    bluetooth = sys.modules["homeassistant.components.bluetooth"]
    monkeypatch.setattr(bluetooth, "async_ble_device_from_address", lambda *args, **kwargs: object())

    retry = types.ModuleType("bleak_retry_connector")

    async def establish_connection(*_args, **_kwargs):
        return client

    retry.establish_connection = establish_connection
    retry.BleakClientWithServiceCache = object
    monkeypatch.setitem(sys.modules, "bleak_retry_connector", retry)

    await coordinator.async_send_cmd("BATH_LAMP")
    assert coordinator.gatt_connected is True

    await asyncio.sleep(0.12)
    assert coordinator.gatt_connected is False
    assert coordinator._client is None
    assert client.is_connected is False

    await coordinator.async_stop()


@pytest.mark.asyncio
async def test_gatt_reconnects_and_holds_after_remote_sync_window(
    coordinator: CoolbathCoordinator, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(
        "custom_components.midea_coolbath.coordinator.GATT_SETTLE_SECONDS", 0
    )
    monkeypatch.setattr(
        "custom_components.midea_coolbath.coordinator.GATT_HOLD_SECONDS", 0.2
    )
    monkeypatch.setattr(
        "custom_components.midea_coolbath.coordinator.GATT_REMOTE_SYNC_SECONDS", 0.05
    )
    client = DiscoveredClient()
    bluetooth = sys.modules["homeassistant.components.bluetooth"]
    connects = {"count": 0}
    monkeypatch.setattr(bluetooth, "async_ble_device_from_address", lambda *args, **kwargs: object())

    retry = types.ModuleType("bleak_retry_connector")

    async def establish_connection(*_args, **_kwargs):
        connects["count"] += 1
        client.is_connected = True
        return client

    retry.establish_connection = establish_connection
    retry.BleakClientWithServiceCache = object
    monkeypatch.setitem(sys.modules, "bleak_retry_connector", retry)

    await coordinator.async_send_cmd("BATH_LAMP")
    assert coordinator.gatt_connected is True
    assert connects["count"] == 1

    await asyncio.sleep(0.25)
    assert coordinator.gatt_connected is False

    await asyncio.sleep(0.08)
    assert coordinator.gatt_connected is True
    assert client.is_connected is True
    assert connects["count"] == 2

    await coordinator.async_send_cmd("BATH_SWING")
    assert connects["count"] == 2
    assert len(client.writes) == 2

    await coordinator.async_stop()


@pytest.mark.asyncio
async def test_gatt_command_during_remote_sync_window_reconnects(
    coordinator: CoolbathCoordinator, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(
        "custom_components.midea_coolbath.coordinator.GATT_SETTLE_SECONDS", 0
    )
    monkeypatch.setattr(
        "custom_components.midea_coolbath.coordinator.GATT_HOLD_SECONDS", 0.05
    )
    monkeypatch.setattr(
        "custom_components.midea_coolbath.coordinator.GATT_REMOTE_SYNC_SECONDS", 0.4
    )
    client = DiscoveredClient()
    bluetooth = sys.modules["homeassistant.components.bluetooth"]
    connects = {"count": 0}
    monkeypatch.setattr(bluetooth, "async_ble_device_from_address", lambda *args, **kwargs: object())

    retry = types.ModuleType("bleak_retry_connector")

    async def establish_connection(*_args, **_kwargs):
        connects["count"] += 1
        client.is_connected = True
        return client

    retry.establish_connection = establish_connection
    retry.BleakClientWithServiceCache = object
    monkeypatch.setitem(sys.modules, "bleak_retry_connector", retry)

    await coordinator.async_send_cmd("BATH_LAMP")
    await asyncio.sleep(0.1)
    assert coordinator.gatt_connected is False

    await coordinator.async_send_cmd("BATH_SWING")
    assert connects["count"] == 2
    assert len(client.writes) == 2
    assert coordinator.gatt_connected is True

    await coordinator.async_stop()
