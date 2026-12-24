"""Capability tests recovered from package-remoter/cool-bath getFunSupport."""

import importlib.util
import sys
from pathlib import Path

CAP_PATH = Path(__file__).resolve().parents[1] / "custom_components" / "midea_coolbath" / "capabilities.py"
SPEC = importlib.util.spec_from_file_location("coolbath_capabilities", CAP_PATH)
capabilities = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules["coolbath_capabilities"] = capabilities
SPEC.loader.exec_module(capabilities)

PROTOCOL_PATH = Path(__file__).resolve().parents[1] / "custom_components" / "midea_coolbath" / "protocol.py"
PROTO_SPEC = importlib.util.spec_from_file_location("coolbath_protocol_for_caps", PROTOCOL_PATH)
protocol = importlib.util.module_from_spec(PROTO_SPEC)
assert PROTO_SPEC.loader is not None
sys.modules["coolbath_protocol_for_caps"] = protocol
PROTO_SPEC.loader.exec_module(protocol)


def test_v1_model_03_has_vent_and_swing_without_night():
    support = capabilities.get_fun_support("", "03")
    assert support["vent"] is True
    assert support["swing"] is True
    assert support["temperature"] is True
    assert support["night"] is False
    assert support["anion"] is False
    assert support["smell"] is False
    keys = capabilities.entity_keys(support, brightness=False)
    assert keys["fan_presets"] == ("换气",)
    assert "强吹风" not in keys["fan_presets"]
    assert "弱吹风" not in keys["fan_presets"]
    assert keys["fan_features"] == ("oscillate",)
    assert keys["switches"] == ("vent",)
    assert "swing" not in keys["switches"]
    assert "night" not in keys["switches"]
    assert "anion" not in keys["switches"]
    assert "smell" not in keys["switches"]
    assert "brightness" not in keys["sensors"]
    assert "env_temp" not in keys["sensors"]
    assert capabilities.brightness_supported("03", False, "") is False


def test_v1_model_63_adds_night_and_anion():
    support = capabilities.get_fun_support("", "63")
    assert support["vent"] is True
    assert support["swing"] is True
    assert support["night"] is True
    assert support["anion"] is True
    assert support["smell"] is False
    keys = capabilities.entity_keys(support, brightness=False)
    assert keys["fan_features"] == ("oscillate",)
    assert keys["switches"] == ("anion", "vent")
    assert "swing" not in keys["switches"]
    assert "night" not in keys["switches"]
    assert "smell" not in keys["switches"]
    assert capabilities.night_folded_into_light(support, brightness=False) is True


def test_v1_model_07_keeps_brightness_from_device_config():
    support = capabilities.get_fun_support("", "07")
    assert support["radar"] is True
    assert support["night"] is False
    assert capabilities.brightness_supported("07", False, "") is True
    keys = capabilities.entity_keys(support, brightness=True)
    assert "bright_plus" in keys["buttons"]
    assert "brightness" in keys["sensors"]


def test_v1_model_e7_includes_smell():
    support = capabilities.get_fun_support("", "e7")
    assert support["night"] is True
    assert support["anion"] is True
    assert support["smell"] is True
    keys = capabilities.entity_keys(support, brightness=True)
    assert "smell" in keys["switches"]
    assert "smell_level" in keys["sensors"]
    # e7 has night and V1 brightness; folding night into brightness would drop BATH_BRIGHT.
    assert "night" in keys["switches"]
    assert capabilities.night_folded_into_light(support, brightness=True) is False


def test_v2_function_des_can_hide_vent_and_show_night():
    # byte0: swing bit1 + night bit5 = 0x22; no vent bit0. byte1 terminator without smell.
    support = capabilities.get_fun_support("2200", "0")
    assert support["vent"] is False
    assert support["swing"] is True
    assert support["night"] is True
    assert support["anion"] is False
    assert support["temperature"] is True
    assert support.get("smell") is False
    keys = capabilities.entity_keys(support, brightness=False)
    assert keys["fan_presets"] == ()
    assert keys["fan_features"] == ("oscillate",)
    assert keys["switches"] == ()
    assert "swing" not in keys["switches"]
    assert "night" not in keys["switches"]
    assert "vent" not in keys["switches"]
    assert "env_temp" not in keys["sensors"]
    assert capabilities.brightness_supported("0", True, "2200") is False
    assert capabilities.night_folded_into_light(support, brightness=False) is True


def test_v2_function_des_full_byte0_and_smell():
    # byte0 all feature bits except continuation; 0x63 = vent|swing|night|anion
    # Use 0xE3 so bit7 continuation is set, then byte1 0x01 smell.
    support = capabilities.get_fun_support("e301", "0")
    assert support["vent"] is True
    assert support["swing"] is True
    assert support["night"] is True
    assert support["anion"] is True
    assert support["smell"] is True
    keys = capabilities.entity_keys(support)
    assert keys["fan_features"] == ("oscillate",)
    assert "vent" in keys["switches"]
    assert "smell" in keys["switches"]
    assert "swing" not in keys["switches"]
    assert "night" not in keys["switches"]


def test_unknown_empty_model_and_function_des_does_not_guess():
    support = capabilities.get_fun_support("", "")
    assert support == {}
    keys = capabilities.entity_keys(support)
    assert keys["fan_presets"] == ()
    assert keys["fan_features"] == ()
    assert keys["buttons"] == ("standby", "strong", "soft")
    assert keys["switches"] == ()
    assert "env_temp" not in keys["sensors"]


def test_v2_empty_function_des_uses_model_zero_bits_not_a_product_name():
    # Mini program falls through to parseInt(deviceModel, 16) when functionDes is empty.
    # V2 advertisements store deviceModel "0", so only vent stays true.
    support = capabilities.get_fun_support("", "0")
    assert support["vent"] is True
    assert support["swing"] is False
    assert support["night"] is False
    assert support["anion"] is False
    assert support["temperature"] is False
    keys = capabilities.entity_keys(support)
    assert keys["fan_presets"] == ("换气",)
    assert keys["fan_features"] == ()
    assert "vent" in keys["switches"]
    assert "night" not in keys["switches"]
    assert "swing" not in keys["switches"]
    assert "env_temp" not in keys["sensors"]


def test_cool_bath_never_creates_env_temp_even_when_temperature_flag_is_set():
    # getFunSupport may set temperature, but the cool-bath page never draws it.
    for function_des, model in (("2200", "0"), ("22", "0"), ("", "03"), ("", "e7")):
        support = capabilities.get_fun_support(function_des, model)
        keys = capabilities.entity_keys(support)
        assert "env_temp" not in keys["sensors"]


def test_soft_wind_preset_matches_cool_bath_label():
    assert protocol.fan_preset({"KITCHEN_WIND_SOFT": True}) == "弱吹风"
