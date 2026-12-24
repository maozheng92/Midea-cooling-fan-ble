"""Constants for the Midea 凉霸 integration."""

DOMAIN = "midea_coolbath"
MANUFACTURER = "美的"
DEFAULT_NAME = "凉霸"
CONF_PROTOCOL_ADDR = "protocol_addr"
CONF_IS_V2 = "is_v2"
CONF_DEVICE_MODEL = "device_model"
CONF_FUNCTION_DES = "function_des"

PLATFORMS = ["fan", "light", "switch", "sensor", "binary_sensor", "button"]

PRESET_STRONG = "强吹风"
PRESET_SOFT = "弱吹风"
PRESET_VENT = "换气"
PRESET_MODES = [PRESET_STRONG, PRESET_SOFT, PRESET_VENT]

ADV_STALE_SECONDS = 30
CMD_ADV_INTERVAL = 0.6
