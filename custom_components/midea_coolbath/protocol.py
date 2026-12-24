"""Midea 凉霸 BLE protocol recovered from 美的照明HOMLUX __APP__.wxapkg.

Source of truth: unpacked main package modules
utils/remoterCrypto.js, utils/remoterProtocol.js, utils/remoterUtils.js,
config/remoter.js. No secrets are included.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

DEVICE_TYPE_COOLBATH = "40"
DEVICE_TYPE_COOLBATH_V2 = "40"

# Phone TX company IDs from remoterUtils.js
MFG_TX_V1 = 0x4D11
MFG_TX_V2 = 0x06A8

# V2 device advertisements use company ID 0x06A8 (WeChat hex prefix a806).
MFG_STATUS_V2 = 0x06A8

CMD = {
    "BATH_ALL_OFF": 13,
    "BATH_LAMP": 6,
    "BATH_NIGHT_LAMP": 8,
    "BATH_AUTO": 25,
    "BATH_DRY": 26,
    "BATH_VENTILATE": 27,
    "BATH_WIND": 29,
    "BATH_WARM_SOFT": 5,
    "BATH_WARM_STRONG": 1,
    "BATH_SWING": 24,
    "BATH_BRIGHT_PLUS": 12,
    "BATH_BRIGHT_MINUS": 10,
    "BATH_TEMPERATURE_ADD": 136,
    "BATH_TEMPERATURE_SUB": 129,
    "BATH_WARM_UP": 140,
    "BATH_ANION": 67,
    "BATH_DELAY_CLOSE": 14,
    "BATH_RADAR": 66,
    "BATH_SMELL": 68,
    "BATH_WIND_FOLLOW": 70,
    "BATH_WIND_AVOID": 71,
    "BATH_SWING_LR": 72,
    "BATH_SWING_UD": 73,
    "BATH_SETTING": 74,
    "KITCHEN_WIND_STRONG": 2,
    "KITCHEN_WIND_SOFT": 3,
    "FACTORY": 19,
    "END": 0,
    "DISCONNECT": 254,
    "QUERY": 75,
}

V1_MODELS = {"03", "07", "23", "63", "e7"}
BRIGHTNESS_MODELS = {"07", "e7"}

GATT_SERVICE_PREFIX = "0000aaaa"

BIT_0 = 0x01
BIT_1 = 0x02
BIT_2 = 0x04
BIT_3 = 0x08
BIT_4 = 0x10
BIT_5 = 0x20
BIT_6 = 0x40
BIT_7 = 0x80

# Official 0x40/0x26 Lua: 0xFF is missing, 0xAA is the unused/invalid sentinel.
TEMP_MISSING = 0xFF
TEMP_SENTINEL = 0xAA
ROOM_TEMP_MIN = -40
ROOM_TEMP_MAX = 80


def ab2hex(data: bytes) -> str:
    return data.hex()


def encode_table(addr_hex: str) -> list[int]:
    """XOR table from remoterCrypto.enCodeData, keyed by the 6-byte protocol addr."""
    raw = [int(addr_hex[i : i + 2], 16) for i in range(0, len(addr_hex), 2)]
    table: list[int] = []
    left = 0
    right = 1
    while True:
        table.append((raw[left] + raw[right]) % 256)
        right += 1
        if right == 6:
            left += 1
            right = 1 + left
        if not left < 5:
            break
    table.append(sum(raw) % 256)
    return table


def xor_codec(payload_hex: str, addr_hex: str, encrypt_index: int) -> bytes:
    table = encode_table(addr_hex)
    data = [int(payload_hex[i : i + 2], 16) for i in range(0, len(payload_hex), 2)]
    idx = encrypt_index & 0x0F
    out = bytearray()
    for value in data:
        out.append(value ^ table[idx % len(table)])
        idx += 1
    return bytes(out)


def general_cmd_string(values: list[int], is_v2: bool = False, is_connected: bool = False) -> str:
    """Build the 电控 payload hex from remoterProtocol.generalCmdString."""
    channel = 0x01
    version = 0x01
    cmd_type = 0x00 if is_v2 else (0x01 if len(values) > 1 else 0x00)
    checksum = channel + version + cmd_type
    data = [channel, version, cmd_type, *values]
    checksum += sum(values)
    max_len = 14 if is_connected else (13 if is_v2 else 14)
    while len(data) <= max_len:
        data.append(0x00)
    data.append(checksum % 256)
    return "".join(f"{b:02x}" for b in data)


def build_adv_payload_v1(payload_hex: str, addr_hex: str, encrypt_index: int, is_factory: bool = False) -> bytes:
    src = 0 if is_factory else 1
    vbcv = int(f"0001{src}001", 2)
    encrypt_flag = int(f"0001{encrypt_index & 0x0F:04b}", 2)
    frame = [vbcv, encrypt_flag]
    frame.extend(int(addr_hex[i : i + 2], 16) for i in range(0, 12, 2))
    channel = int(payload_hex[0:2], 16)
    encrypted = xor_codec(payload_hex[2:], addr_hex, encrypt_index)
    frame.append(channel)
    frame.extend(encrypted)
    return bytes(frame)


def build_adv_payload_v2(payload_hex: str, addr_hex: str, encrypt_index: int) -> bytes:
    frame = [0x81, 0x0F, 0x09 | ((encrypt_index & 0x0F) << 4)]
    frame.extend(int(addr_hex[i : i + 2], 16) for i in range(0, 12, 2))
    frame.extend(xor_codec(payload_hex, addr_hex, encrypt_index))
    return bytes(frame)


def build_gatt_frame(payload_hex: str, addr_hex: str, encrypt_index: int, opcode: int = 0x0B) -> bytes:
    encrypted = xor_codec(payload_hex, addr_hex, encrypt_index)
    frame = bytearray([0x00, ((encrypt_index & 0x0F) << 4) | (opcode & 0x0F)])
    frame.extend(encrypted)
    frame[0] = len(frame) - 2
    return bytes(frame)


def parse_gatt_notify(data: bytes, addr_hex: str) -> str | None:
    if len(data) < 3 or data[0] != len(data) - 1:
        return None
    encrypt_index = (data[1] & 0xF0) >> 4
    payload_hex = data[2:].hex()
    return xor_codec(payload_hex, addr_hex, encrypt_index).hex()


def _bytes_from_hex(payload_hex: str) -> list[int]:
    return [int(payload_hex[i : i + 2], 16) for i in range(0, len(payload_hex) - 1, 2)]


def parse_payload_v1(payload_hex: str) -> dict[str, Any]:
    buf = _bytes_from_hex(payload_hex)
    if len(buf) < 8:
        return {}
    mode = buf[4]
    flags = buf[7] if len(buf) > 7 else 0
    return {
        "BATH_LAMP": bool(buf[1]),
        "BATH_BRIGHT": buf[2],
        "BATH_NIGHT_LAMP": bool(buf[3]),
        "BATH_DRY": bool(mode & BIT_0),
        "BATH_VENTILATE": bool(mode & BIT_1),
        "BATH_WIND": bool(mode & BIT_2),
        "KITCHEN_WIND_STRONG": bool(mode & BIT_2),
        "BATH_WARM_SOFT": bool(mode & BIT_3),
        "BATH_WARM_STRONG": bool(mode & BIT_4),
        "BATH_WARM_UP": bool(mode & BIT_5),
        "BATH_AUTO": bool(mode & BIT_6),
        "KITCHEN_WIND_SOFT": bool(mode & BIT_7),
        "BATH_TEMPERATURE": buf[5],
        "BATH_TEMPERATURE_ENV": buf[6],
        "BATH_SWING": bool(flags & BIT_4),
        "BATH_ANION": bool(flags & BIT_6),
        "BLOW_GEAR": (buf[8] & 0x07) if len(buf) > 8 else 0,
        "VENT_GEAR": (buf[9] & 0x07) if len(buf) > 9 else 0,
    }


def parse_payload_v2(payload_hex: str, packet_has_type: bool = False) -> dict[str, Any]:
    buf = _bytes_from_hex(payload_hex)
    if not buf:
        return {}
    packet_type = buf[0] if packet_has_type else 0
    offset = 1 if packet_has_type else 0
    if packet_type not in (0, 3) and packet_has_type:
        if packet_type == 1 and len(buf) >= offset + 3:
            return {
                "isV2": True,
                "S_AWAKE_WORDS": buf[offset],
                "S_VOICE": bool(buf[offset + 1] & BIT_0),
                "S_VOLUME": (buf[offset + 1] & 0x06) >> 1,
                "S_BODY_AWAKE": bool(buf[offset + 1] & BIT_3),
                "S_OP_AWAKE": bool(buf[offset + 1] & BIT_4),
                "S_PULL_TIP": bool(buf[offset + 1] & BIT_5),
                "S_HAND_FUN": buf[offset + 2] & BIT_0,
            }
        return {}
    if len(buf) < offset + 7:
        return {}
    lamp = buf[offset] & 0x01
    night = buf[offset + 2] & 0x01
    if lamp > 1 or night > 1:
        return {}
    mode = buf[offset + 3]
    flags = buf[offset + 6] if len(buf) > offset + 6 else 0
    extra = buf[offset + 10] if len(buf) > offset + 10 else 0
    gear_byte = buf[offset + 7] if len(buf) > offset + 7 else 0
    vent_byte = buf[offset + 8] if len(buf) > offset + 8 else 0
    result = {
        "isV2": True,
        "BATH_LAMP": bool(lamp),
        "BATH_BRIGHT": buf[offset + 1],
        "BATH_NIGHT_LAMP": bool(night),
        "BATH_DRY": bool(mode & BIT_0),
        "BATH_VENTILATE": bool(mode & BIT_1),
        "BATH_WIND": bool(mode & BIT_2),
        "KITCHEN_WIND_STRONG": bool(mode & BIT_2),
        "BATH_WARM_SOFT": bool(mode & BIT_3),
        "BATH_WARM_STRONG": bool(mode & BIT_4),
        "BATH_WARM_UP": bool(mode & BIT_5),
        "BATH_AUTO": bool(mode & BIT_6),
        "KITCHEN_WIND_SOFT": bool(mode & BIT_7),
        "BATH_TEMPERATURE": buf[offset + 4] if len(buf) > offset + 4 else 0,
        "BATH_TEMPERATURE_ENV": buf[offset + 5] if len(buf) > offset + 5 else 0,
        "BATH_SWING": bool(flags & BIT_4),
        "BATH_ANION": bool(flags & BIT_6),
        "BATH_SMELL": bool(flags & BIT_7),
        "BLOW_GEAR": gear_byte & 0x07,
        "VENT_GEAR": vent_byte & 0x07,
        "SMELL_LEVEL": (vent_byte & 0xE0) >> 5,
        "BATH_DELAY_CLOSE": buf[offset + 9] if len(buf) > offset + 9 else 0,
        "BATH_SWING_UD": bool(extra & BIT_0),
        "BATH_SWING_LR": bool(extra & BIT_1),
        "BATH_WIND_FOLLOW": bool(extra & BIT_2),
        "BATH_WIND_AVOID": bool(extra & BIT_3),
    }
    if packet_has_type and packet_type == 3:
        result["VENT_GEAR"] = (gear_byte & 0x38) >> 3
    return result


def _func_codes(adv: bytes, start: int = 11) -> list[int]:
    codes: list[int] = []
    idx = start
    while idx < len(adv):
        value = adv[idx]
        codes.append(value)
        idx += 1
        if (value & 0x80) == 0:
            break
    return codes


@dataclass
class CoolbathAdvertisement:
    addr: str
    device_type: str
    device_model: str
    is_v2: bool
    function_des: str
    payload: str
    state: dict[str, Any]
    connect: bool = False
    version: int = 1
    manufacturer_id: int = 0
    raw_hex: str = ""
    rssi_threshold: int | None = None
    extra: dict[str, Any] = field(default_factory=dict)


def wechat_advertis_hex(manufacturer_id: int, manufacturer_data: bytes) -> str:
    """Rebuild WeChat advertisData hex: company ID little-endian + payload."""
    return manufacturer_id.to_bytes(2, "little").hex() + manufacturer_data.hex()


def parse_advertisement(manufacturer_id: int, manufacturer_data: bytes) -> CoolbathAdvertisement | None:
    """Parse a bleak advertisement using the mini program searchDeviceCallBack rules."""
    raw = manufacturer_id.to_bytes(2, "little") + manufacturer_data
    hexstr = raw.hex()
    prefix = hexstr[:4]
    if prefix == "a806":
        if len(raw) < 12 or raw[2] != 0x81:
            return None
        type_nibble = raw[3] & 0x0F
        if type_nibble != 1:
            return None
        rssi_idx = (raw[3] & 0x70) >> 4
        rssi_table = [-90, -85, -80, -75, -70, -65, -60, -55]
        addr = hexstr[10:22]
        codes = _func_codes(raw, 11)
        function_des = "".join(f"{c:02x}" for c in codes)
        payload = hexstr[22 + 2 * len(codes) :]
        packet_has_type = len(codes) >= 2 and bool(codes[1] & 0x08)
        flags = raw[4] if len(raw) > 4 else 0
        state = parse_payload_v2(payload, packet_has_type)
        return CoolbathAdvertisement(
            addr=addr,
            device_type=DEVICE_TYPE_COOLBATH,
            device_model="0",
            is_v2=True,
            function_des=function_des,
            payload=payload,
            state=state,
            connect=bool(flags & 0x02),
            version=2,
            manufacturer_id=manufacturer_id,
            raw_hex=hexstr,
            rssi_threshold=rssi_table[rssi_idx] if rssi_idx < len(rssi_table) else None,
            extra={
                "src": (flags & 0x08) >> 3,
                "btp": bool(flags & 0x04),
                "visibility": bool(flags & 0x01),
                "encrypt_index": (flags & 0xF0) >> 4,
            },
        )

    device_type = prefix[2:]
    if device_type.lower() != DEVICE_TYPE_COOLBATH:
        return None
    if len(hexstr) < 22:
        return None
    vbcv = hexstr[4:6]
    encrypt_flag = hexstr[6:8]
    addr = hexstr[8:20]
    model = hexstr[20:22]
    payload = hexstr[22:]
    vbcv_bits = f"{int(vbcv, 16):08b}"
    enc_bits = f"{int(encrypt_flag, 16):08b}"
    state = parse_payload_v1(payload)
    return CoolbathAdvertisement(
        addr=addr,
        device_type=DEVICE_TYPE_COOLBATH,
        device_model=model.lower(),
        is_v2=False,
        function_des="",
        payload=payload,
        state=state,
        connect=bool(int(vbcv_bits[6])),
        version=int(vbcv_bits[:4], 2),
        manufacturer_id=manufacturer_id,
        raw_hex=hexstr,
        extra={
            "src": int(vbcv_bits[4]),
            "btp": bool(int(vbcv_bits[5])),
            "visibility": bool(int(vbcv_bits[7])),
            "encrypt_type": int(enc_bits[:4], 2),
            "encrypt_index": int(enc_bits[4:], 2),
        },
    )


def parse_manufacturer_map(manufacturer_data: dict[int, bytes]) -> CoolbathAdvertisement | None:
    for manufacturer_id, payload in manufacturer_data.items():
        parsed = parse_advertisement(manufacturer_id, payload)
        if parsed is not None:
            return parsed
    return None


def _function_des_codes(function_des: str) -> list[int]:
    hexstr = function_des or ""
    return [int(hexstr[i : i + 2], 16) for i in range(0, len(hexstr) - 1, 2)]


def parse_gatt_status(
    decrypted_hex: str,
    parsed_adv: CoolbathAdvertisement | None = None,
    *,
    is_v2: bool = False,
    function_des: str = "",
) -> dict[str, Any]:
    """Parse a decrypted cool-bath GATT notify the same way as the control page.

    ``package-remoter/cool-bath`` ``receiveBluetoothData``:
    - non-empty ``functionDes``: drop that hex prefix and ``parsePayloadV2``
    - empty ``functionDes``: drop the first payload byte and ``parsePayload``

    V2 QUERY replies can arrive before the next advertisement is stored. Falling
    back to the V1 layout reads ``BATH_SWING`` from the gear byte, so swing stays
    off. Callers should pass the configured ``is_v2`` / ``functionDes`` when the
    last advertisement is missing.
    """
    if not decrypted_hex:
        return {}
    function_des = function_des or (parsed_adv.function_des if parsed_adv else "")
    is_v2 = bool(
        function_des
        or is_v2
        or (parsed_adv.is_v2 if parsed_adv else False)
    )
    if is_v2:
        skip = len(function_des)
        body = decrypted_hex[skip:] if skip and len(decrypted_hex) > skip else decrypted_hex
        codes = _function_des_codes(function_des)
        packet_has_type = len(codes) >= 2 and bool(codes[1] & 0x08)
        state = parse_payload_v2(body, packet_has_type)
        if state:
            return state
        return parse_payload_v2(decrypted_hex, packet_has_type)
    body = decrypted_hex[2:] if len(decrypted_hex) > 2 else decrypted_hex
    state = parse_payload_v1(body)
    return state or parse_payload_v1(decrypted_hex)


def decode_temperature_byte(raw: Any) -> int | None:
    """Decode a Midea bath/cool-bath temperature byte to signed Celsius.

    Matches the official 0x40 Lua current_temperature rules, except 0xAA is
    treated as unavailable instead of the Lua sentinel value -9. Values above
    127 are two's-complement negatives. 0xFF means the field is absent.
    """
    if raw is None:
        return None
    value = int(raw) & 0xFF
    if value in (TEMP_MISSING, TEMP_SENTINEL):
        return None
    if value > 127:
        value -= 256
    if value < ROOM_TEMP_MIN or value > ROOM_TEMP_MAX:
        return None
    return value


def env_temperature_celsius(state: dict[str, Any]) -> int | None:
    """Return room temperature in Celsius from a parsed 凉霸 status dict.

    The mini program stores BATH_TEMPERATURE_ENV as a raw byte and never
    displays it. Unused units send 0xAA (170). BATH_TEMPERATURE is the
    heating/bath setpoint on the shared 26/40 BLE frame: a recovered bath
    status capture labels that byte as the heat setpoint (0xFF when heat is
    off) and the ENV slot as a blow countdown. WiFi 0x40 current_temperature
    lives in a longer UART body that this compact BLE status does not carry.
    GATT QUERY on the cool-bath page is parsed with the same compact layout.

    Room temperature comes from a valid BATH_TEMPERATURE_ENV reading. When
    that byte is the sentinel, the sensor stays unknown.
    """
    return decode_temperature_byte(state.get("BATH_TEMPERATURE_ENV"))


# 凉霸 吹风档位: cool-bath uses strong/weak status bits, not BLOW_GEAR.
BLOW_LEVEL_OFF = 0
BLOW_LEVEL_SOFT = 1
BLOW_LEVEL_STRONG = 2


def blow_level(state: dict[str, Any]) -> int | None:
    """Return 凉霸 wind level from the mini program strong/weak status bits.

    ``package-remoter/cool-bath`` lights 强吹风 from ``KITCHEN_WIND_STRONG``
    (mode bit 2) and 弱吹风 from ``KITCHEN_WIND_SOFT`` (mode bit 7). It never
    reads ``BLOW_GEAR``, which is the bath-heater numeric gear and stays 0 on
    this two-speed fan. 0 means wind is off.
    """
    if "KITCHEN_WIND_STRONG" not in state and "KITCHEN_WIND_SOFT" not in state:
        return None
    if state.get("KITCHEN_WIND_STRONG"):
        return BLOW_LEVEL_STRONG
    if state.get("KITCHEN_WIND_SOFT"):
        return BLOW_LEVEL_SOFT
    return BLOW_LEVEL_OFF


def fan_is_on(state: dict[str, Any]) -> bool:
    return bool(
        state.get("KITCHEN_WIND_STRONG")
        or state.get("KITCHEN_WIND_SOFT")
        or state.get("BATH_VENTILATE")
        or state.get("BATH_WIND")
    )


def fan_preset(state: dict[str, Any]) -> str | None:
    if state.get("KITCHEN_WIND_STRONG"):
        return "强吹风"
    if state.get("KITCHEN_WIND_SOFT"):
        return "弱吹风"
    if state.get("BATH_VENTILATE"):
        return "换气"
    return None


def swing_is_on(state: dict[str, Any]) -> bool | None:
    """Return cool-bath 摆风 from ``BATH_SWING``.

    The control page sets the swing button from ``devStatus.BATH_SWING`` after
    advertisement or GATT status is parsed. Missing status stays unknown.
    """
    if "BATH_SWING" not in state:
        return None
    return bool(state.get("BATH_SWING"))
