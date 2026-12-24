"""Protocol tests against frames recovered from the Homlux mini program."""

import importlib.util
import sys
from pathlib import Path

PROTOCOL_PATH = Path(__file__).resolve().parents[1] / "custom_components" / "midea_coolbath" / "protocol.py"
SPEC = importlib.util.spec_from_file_location("coolbath_protocol", PROTOCOL_PATH)
protocol = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules["coolbath_protocol"] = protocol
SPEC.loader.exec_module(protocol)

CMD = protocol.CMD
ADDR = "7da849700000"


def test_encode_table_matches_miniprogram_algorithm():
    table = protocol.encode_table(ADDR)
    assert table == [0x25, 0xC6, 0xED, 0x7D, 0x7D, 0xF1, 0x18, 0xA8, 0xA8, 0xB9, 0x49, 0x49, 0x70, 0x70, 0x00, 0xDE]


def test_general_cmd_lamp_v1():
    payload = protocol.general_cmd_string([CMD["BATH_LAMP"]], is_v2=False)
    raw = bytes.fromhex(payload)
    assert raw[0] == 0x01
    assert raw[1] == 0x01
    assert raw[2] == 0x00
    assert raw[3] == 0x06
    assert raw[-1] == (0x01 + 0x01 + 0x00 + 0x06) % 256
    assert len(raw) == 16


def test_general_cmd_v2_and_connected_lengths():
    v2 = bytes.fromhex(protocol.general_cmd_string([CMD["KITCHEN_WIND_STRONG"]], is_v2=True))
    connected = bytes.fromhex(
        protocol.general_cmd_string([CMD["KITCHEN_WIND_STRONG"]], is_v2=True, is_connected=True)
    )
    assert len(v2) == 15
    assert len(connected) == 16
    assert v2[2] == 0x00
    assert connected[3] == 0x02


def test_xor_roundtrip():
    payload = protocol.general_cmd_string([CMD["BATH_SWING"]], is_v2=True)
    encrypted = protocol.xor_codec(payload, ADDR, 7)
    assert protocol.xor_codec(encrypted.hex(), ADDR, 7).hex() == payload


def test_v1_adv_contains_addr_and_channel():
    payload = protocol.general_cmd_string([CMD["BATH_LAMP"]])
    frame = protocol.build_adv_payload_v1(payload, ADDR, 3)
    assert frame[2:8].hex() == ADDR
    assert frame[8] == 0x01


def test_v2_adv_header():
    payload = protocol.general_cmd_string([CMD["BATH_VENTILATE"]], is_v2=True)
    frame = protocol.build_adv_payload_v2(payload, ADDR, 4)
    assert frame[0] == 0x81
    assert frame[1] == 0x0F
    assert frame[2] == (0x09 | (4 << 4))
    assert frame[3:9].hex() == ADDR


def test_gatt_notify_roundtrip():
    payload = protocol.general_cmd_string([CMD["BATH_LAMP"]], is_v2=True, is_connected=True)
    frame = protocol.build_gatt_frame(payload, ADDR, 5)
    # TX length is frame_length-2; notify parser expects length-1, matching the mini program helpers.
    notify = bytearray(frame)
    notify[0] = len(notify) - 1
    assert protocol.parse_gatt_notify(bytes(notify), ADDR) == payload


def test_parse_v1_coolbath_status():
    payload = "00" + "01" + "28" + "00" + "04" + "00" + "1a" + "10" + "02" + "00"
    state = protocol.parse_payload_v1(payload)
    assert state["BATH_LAMP"] is True
    assert state["BATH_BRIGHT"] == 0x28
    assert state["KITCHEN_WIND_STRONG"] is True
    assert state["BATH_SWING"] is True
    assert state["BATH_TEMPERATURE_ENV"] == 0x1A


def test_parse_v2_coolbath_status():
    payload = "01" + "32" + "01" + "82" + "00" + "19" + "50" + "01" + "02" + "05" + "03"
    state = protocol.parse_payload_v2(payload)
    assert state["BATH_LAMP"] is True
    assert state["BATH_BRIGHT"] == 0x32
    assert state["BATH_NIGHT_LAMP"] is True
    assert state["KITCHEN_WIND_SOFT"] is True
    assert state["BATH_SWING"] is True
    assert state["BATH_ANION"] is True
    assert state["BATH_DELAY_CLOSE"] == 5
    assert state["BATH_SWING_UD"] is True
    assert state["BATH_SWING_LR"] is True
    assert state["BATH_SMELL"] is False
    assert state["SMELL_LEVEL"] == 0
    assert state["BATH_WIND_FOLLOW"] is False
    assert state["BATH_WIND_AVOID"] is False


def test_parse_v2_smell_follow_and_delay_fields():
    # flags 0xD0: swing + anion + smell; vent byte 0x42: gear 2, smell level 2; extra 0x0C: follow + avoid
    payload = "01" + "32" + "01" + "82" + "00" + "19" + "d0" + "01" + "42" + "0a" + "0c"
    state = protocol.parse_payload_v2(payload)
    assert state["BATH_SMELL"] is True
    assert state["SMELL_LEVEL"] == 2
    assert state["VENT_GEAR"] == 2
    assert state["BATH_DELAY_CLOSE"] == 0x0A
    assert state["BATH_WIND_FOLLOW"] is True
    assert state["BATH_WIND_AVOID"] is True
    assert state["BATH_SWING_UD"] is False
    assert state["BATH_SWING_LR"] is False


def test_main_package_coolbath_commands_are_defined():
    expected = {
        "BATH_DELAY_CLOSE": 14,
        "BATH_SMELL": 68,
        "BATH_WIND_FOLLOW": 70,
        "BATH_WIND_AVOID": 71,
        "BATH_SWING_LR": 72,
        "BATH_SWING_UD": 73,
        "BATH_NIGHT_LAMP": 8,
        "BATH_ANION": 67,
        "BATH_SWING": 24,
        "BATH_VENTILATE": 27,
        "FACTORY": 19,
    }
    for key, value in expected.items():
        assert CMD[key] == value
    payload = bytes.fromhex(protocol.general_cmd_string([CMD["BATH_DELAY_CLOSE"]], is_v2=True))
    assert payload[3] == 14


def test_parse_v1_advertisement_type_40():
    raw = bytes.fromhex("11401911" + ADDR + "03" + "0001280004001a100200")
    parsed = protocol.parse_advertisement(0x4011, raw[2:])
    assert parsed is not None
    assert parsed.device_type == "40"
    assert parsed.addr == ADDR
    assert parsed.device_model == "03"
    assert parsed.state["BATH_LAMP"] is True


def test_env_temperature_sentinel_stays_unknown():
    # User report: HA first showed 170 °C (0xAA), then 未知 after that
    # sentinel was rejected. Compact BLE status carries BATH_TEMPERATURE as
    # the heat/bath setpoint and BATH_TEMPERATURE_ENV as the named ENV byte.
    payload = "01" + "32" + "01" + "82" + "ff" + "aa" + "50" + "01" + "02" + "05" + "03"
    state = protocol.parse_payload_v2(payload)
    assert state["BATH_TEMPERATURE"] == 0xFF
    assert state["BATH_TEMPERATURE_ENV"] == 0xAA
    assert protocol.env_temperature_celsius(state) is None


def test_env_temperature_does_not_use_setpoint_fallback():
    payload = "01" + "32" + "01" + "82" + "24" + "aa" + "50" + "01" + "02" + "05" + "03"
    state = protocol.parse_payload_v2(payload)
    assert state["BATH_TEMPERATURE"] == 36
    assert state["BATH_TEMPERATURE_ENV"] == 0xAA
    assert protocol.env_temperature_celsius(state) is None
    invented = protocol.parse_payload_v2(
        "01" + "32" + "01" + "82" + "10" + "aa" + "50" + "01" + "02" + "05" + "03"
    )
    assert invented["BATH_TEMPERATURE"] == 0x10
    assert protocol.env_temperature_celsius(invented) is None


def test_env_temperature_valid_env_byte():
    payload = "00" + "01" + "28" + "00" + "04" + "00" + "10" + "10" + "02" + "00"
    state = protocol.parse_payload_v1(payload)
    assert state["BATH_TEMPERATURE_ENV"] == 0x10
    assert protocol.env_temperature_celsius(state) == 16


def test_env_temperature_signed_byte_and_missing():
    assert protocol.decode_temperature_byte(0xF6) == -10
    assert protocol.decode_temperature_byte(0xFF) is None
    assert protocol.decode_temperature_byte(0xAA) is None
    assert protocol.env_temperature_celsius(
        {"BATH_TEMPERATURE": 0xFF, "BATH_TEMPERATURE_ENV": 0xAA}
    ) is None
    assert protocol.env_temperature_celsius({"BATH_TEMPERATURE": 16}) is None


def test_gatt_query_status_uses_same_compact_temperature_bytes():
    # Cool-bath QUERY notify is sliced like the advertisement payload and
    # parsed with parsePayloadV2 / parsePayload. No extra room-temperature byte.
    adv = protocol.CoolbathAdvertisement(
        addr=ADDR,
        device_type="40",
        device_model="0",
        is_v2=True,
        function_des="00",
        payload="",
        state={},
    )
    decrypted = "00" + "01320182ffaa5001020503"
    state = protocol.parse_gatt_status(decrypted, adv)
    assert state["BATH_TEMPERATURE"] == 0xFF
    assert state["BATH_TEMPERATURE_ENV"] == 0xAA
    assert protocol.env_temperature_celsius(state) is None


def test_blow_level_uses_strong_and_soft_bits_when_blow_gear_is_zero():
    # User report: 吹风档位 stayed 0 in both 强吹风 and 弱吹风.
    # cool-bath reads KITCHEN_WIND_STRONG (mode bit 2) and KITCHEN_WIND_SOFT
    # (mode bit 7). BLOW_GEAR is the bath numeric gear and can stay 0.
    v1_strong = protocol.parse_payload_v1("0001280004001a100000")
    v1_soft = protocol.parse_payload_v1("0001280080001a100000")
    v1_off = protocol.parse_payload_v1("0001280000001a100000")
    assert v1_strong["BLOW_GEAR"] == 0
    assert v1_soft["BLOW_GEAR"] == 0
    assert v1_strong["KITCHEN_WIND_STRONG"] is True
    assert v1_soft["KITCHEN_WIND_SOFT"] is True
    assert protocol.blow_level(v1_strong) == 2
    assert protocol.blow_level(v1_soft) == 1
    assert protocol.blow_level(v1_off) == 0

    v2_strong = protocol.parse_payload_v2("013201040010195000020503")
    v2_soft = protocol.parse_payload_v2("013201800010195000020503")
    v2_off = protocol.parse_payload_v2("013201000010195000020503")
    assert v2_strong["BLOW_GEAR"] == 0
    assert v2_soft["BLOW_GEAR"] == 0
    assert v2_strong["KITCHEN_WIND_STRONG"] is True
    assert v2_soft["KITCHEN_WIND_SOFT"] is True
    assert protocol.blow_level(v2_strong) == 2
    assert protocol.blow_level(v2_soft) == 1
    assert protocol.blow_level(v2_off) == 0
    assert protocol.blow_level({}) is None


def test_parse_v2_advertisement_coolbath():
    body = bytes.fromhex("815111" + ADDR + "00" + "0132018200195001020503")
    parsed = protocol.parse_advertisement(0x06A8, body)
    assert parsed is not None
    assert parsed.is_v2 is True
    assert parsed.device_type == "40"
    assert parsed.addr == ADDR
    assert parsed.device_model == "0"
    assert parsed.state["BATH_LAMP"] is True
    assert parsed.state["KITCHEN_WIND_SOFT"] is True
    assert parsed.state["BATH_SWING"] is True
    swing_off = protocol.parse_advertisement(
        0x06A8, bytes.fromhex("815111" + ADDR + "00" + "0132018200194001020503")
    )
    assert swing_off is not None
    assert swing_off.state["BATH_SWING"] is False
    assert protocol.swing_is_on(swing_off.state) is False


def test_gatt_status_reads_bath_swing_without_prior_advertisement():
    # V2 QUERY notify is functionDes + compact status. Parsing that frame as V1
    # reads BATH_SWING from the gear byte, so swing stays false.
    payload_on = "0132018200195001020503"
    payload_off = "0132018200194001020503"
    state_on = protocol.parse_gatt_status(
        "22" + payload_on, None, is_v2=True, function_des="22"
    )
    state_off = protocol.parse_gatt_status(
        "22" + payload_off, None, is_v2=True, function_des="22"
    )
    assert state_on["BATH_SWING"] is True
    assert state_off["BATH_SWING"] is False
    assert protocol.swing_is_on(state_on) is True
    misparsed = protocol.parse_gatt_status("22" + payload_on, None)
    assert misparsed["BATH_SWING"] is False
