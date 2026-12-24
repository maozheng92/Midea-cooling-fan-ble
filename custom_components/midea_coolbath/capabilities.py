"""凉霸 capability bits recovered from package-remoter/cool-bath.

The control page decides visible buttons in getFunSupport / configBtns:

- Non-empty functionDes: V2 bytes. Byte 0 bit0 vent, bit1 swing, bit5 night,
  bit6 anion. Byte 1 bit0 smell. Temperature is always true.
- Empty functionDes and empty model: no capability flags.
- Empty functionDes and a model byte: V1 model bits. Bit1 swing, bit5 night,
  bit6 anion, bit7 smell, bit0 temperature. Vent is always true.

The page always shows 强吹风, 弱吹风, 开机 and 照明. It hides 换气, 摆风,
负离子 and 夜灯 when the matching flag is missing or false. getFunSupport
also computes a temperature flag, but the cool-bath page never draws a
temperature readout, so this integration does not create 环境温度.

This module does not map product names such as B3P to a protocol model.
"""

from __future__ import annotations

from typing import Any

# V1 models whose main-package deviceConfig joystick exposes brightness.
BRIGHTNESS_MODELS = {"07", "e7"}


def _function_des_bytes(function_des: str) -> list[int]:
    hexstr = (function_des or "").strip()
    codes: list[int] = []
    for index in range(0, len(hexstr) - 1, 2):
        codes.append(int(hexstr[index : index + 2], 16))
    return codes


def get_fun_support(function_des: str = "", device_model: str = "") -> dict[str, bool]:
    """Mirror cool-bath getFunSupport using functionDes, then the model byte."""
    function_des = function_des or ""
    device_model = (device_model or "").strip()
    if len(function_des) > 0:
        codes = _function_des_bytes(function_des)
        support: dict[str, bool] = {}
        if codes:
            first = codes[0]
            support = {
                "vent": bool(first & 0x01),
                "swing": bool(first & 0x02),
                "radar": bool(first & 0x04),
                "colorful": bool(first & 0x08),
                "DC": bool(first & 0x10),
                "night": bool(first & 0x20),
                "anion": bool(first & 0x40),
                "temperature": True,
            }
        if len(codes) > 1:
            second = codes[1]
            support["smell"] = bool(second & 0x01)
            support["connectSet"] = bool(second & 0x08)
            support["offlineVoice"] = bool(second & 0x10)
        return support
    if device_model == "":
        return {}
    model = int(device_model, 16)
    return {
        "temperature": bool(model & 0x01),
        "swing": bool(model & 0x02),
        "radar": bool(model & 0x04),
        "colorful": bool(model & 0x08),
        "DC": bool(model & 0x10),
        "night": bool(model & 0x20),
        "anion": bool(model & 0x40),
        "smell": bool(model & 0x80),
        "vent": True,
        "connectSet": False,
        "offlineVoice": False,
    }


def has_capability(support: dict[str, bool], key: str) -> bool:
    """Missing flags are treated as unsupported, matching configBtns."""
    return bool(support.get(key))


def brightness_supported(device_model: str, is_v2: bool, function_des: str = "") -> bool:
    """Brightness is a V1 07/e7 joystick feature, not a cool-bath functionDes bit.

    V2 advertisements set deviceModel to "0" and the cool-bath page has no
    brightness control, so V2 does not get brightness entities.
    """
    if is_v2 or (function_des or ""):
        return False
    return (device_model or "").lower() in BRIGHTNESS_MODELS


def night_folded_into_light(support: dict[str, bool], *, brightness: bool = False) -> bool:
    """Fold 夜灯 into 照明 as two levels unless V1 07/e7 already use real brightness.

    V1 e7 has both a night-lamp bit and joystick brightness plus/minus. Mapping
    Home Assistant brightness to night versus main lamp would drop BATH_BRIGHT
    and the relative step commands, so that model keeps the separate 夜灯 switch.
    """
    return has_capability(support, "night") and not brightness


def entity_keys(support: dict[str, bool], *, brightness: bool = False) -> dict[str, tuple[str, ...]]:
    """Return the integration entities created for one capability set."""
    fan_presets: list[str] = []
    fan_features: list[str] = []
    switches: list[str] = []
    sensors = ["blow_gear", "rssi"]
    buttons = ["standby", "strong", "soft"]
    if has_capability(support, "swing"):
        fan_features.append("oscillate")
    if has_capability(support, "night") and not night_folded_into_light(
        support, brightness=brightness
    ):
        switches.append("night")
    if has_capability(support, "anion"):
        switches.append("anion")
    if has_capability(support, "vent"):
        fan_presets.append("换气")
        switches.append("vent")
        sensors.append("vent_gear")
    if has_capability(support, "smell"):
        switches.append("smell")
        sensors.append("smell_level")
    # Cool-bath never displays temperature, even when getFunSupport sets the flag.
    if brightness:
        buttons.extend(["bright_plus", "bright_minus"])
        sensors.append("brightness")
    return {
        "fan_presets": tuple(fan_presets),
        "fan_features": tuple(fan_features),
        "switches": tuple(switches),
        "sensors": tuple(sensors),
        "buttons": tuple(buttons),
        "lights": ("light",),
        "binary_sensors": ("online", "bluetooth"),
    }


def capabilities_from_entry_data(data: dict[str, Any]) -> tuple[dict[str, bool], bool]:
    function_des = str(data.get("function_des") or "")
    device_model = str(data.get("device_model") or "")
    is_v2 = bool(data.get("is_v2"))
    support = get_fun_support(function_des, device_model)
    return support, brightness_supported(device_model, is_v2, function_des)
