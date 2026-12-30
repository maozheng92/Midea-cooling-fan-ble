"""Constants for the Midea 凉霸 integration."""

DOMAIN = "midea_coolbath"
MANUFACTURER = "美的"
DEFAULT_NAME = "凉霸"
# V2 advertisements do not carry a product model byte. The mini program and
# protocol store the placeholder "0". This integration's V2 devices are shown
# as 凉霸 B3P; that string is a display name, not a protocol mapping.
V2_PLACEHOLDER_MODEL = "0"
V2_DISPLAY_NAME = "凉霸 B3P"
CONF_PROTOCOL_ADDR = "protocol_addr"
CONF_IS_V2 = "is_v2"
CONF_DEVICE_MODEL = "device_model"
CONF_FUNCTION_DES = "function_des"


def is_v2_placeholder_model(device_model: str) -> bool:
    """Return True when the protocol model is the V2 placeholder "0"."""
    return (device_model or "").strip() == V2_PLACEHOLDER_MODEL


def default_device_name(device_model: str = "", is_v2: bool = False) -> str:
    """Default Home Assistant device name for this 凉霸."""
    if is_v2_placeholder_model(device_model) or (is_v2 and not (device_model or "").strip()):
        return V2_DISPLAY_NAME
    return DEFAULT_NAME


def device_model_display(device_model: str = "", is_v2: bool = False) -> str:
    """Device-info model string. Hide the V2 placeholder "0"."""
    model = (device_model or "").strip()
    if is_v2_placeholder_model(model) or (is_v2 and not model):
        return V2_DISPLAY_NAME
    if not model:
        model = "ble"
    return f"{DEFAULT_NAME} {model}"


def device_registry_name(title: str | None, device_model: str = "", is_v2: bool = False) -> str:
    """Keep a user-chosen title; replace the old default 凉霸 on V2 devices."""
    default = default_device_name(device_model, is_v2)
    if not title or title == DEFAULT_NAME:
        return default
    return title


PLATFORMS = ["fan", "light", "switch", "sensor", "binary_sensor", "button"]

PRESET_STRONG = "强吹风"
PRESET_SOFT = "弱吹风"
PRESET_VENT = "换气"
PRESET_MODES = [PRESET_STRONG, PRESET_SOFT, PRESET_VENT]

# Home Assistant drops unchanged advertisements from async_register_callback.
# Keep availability in line with the Bluetooth connectable fallback window so
# an idle 凉霸 that keeps repeating the same status packet stays controllable.
ADV_STALE_SECONDS = 195
CMD_ADV_INTERVAL = 0.6
# If the connectable BLEDevice is missing after idle, wait this long for a
# fresh advertisement before giving up on GATT.
GATT_REDISCOVER_SECONDS = 8.0
# After a GATT write, wait briefly for the device to apply the command.
GATT_SETTLE_SECONDS = 0.4
# Keep the GATT link open briefly after a command so the next control does
# not pay another connect/discover delay. Disconnect afterwards so status
# advertisements resume for Home Assistant and the physical remote.
# Two seconds covers a rapid follow-up command and still lets the remote
# catch a status packet soon after the last write.
GATT_HOLD_SECONDS = 2.0
