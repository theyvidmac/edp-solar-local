DOMAIN = 'edp_solar_local'
CONF_MAC = 'mac'
# Seconds between entity state writes (option); the meter streams about one reading per second.
CONF_UPDATE_INTERVAL = 'update_interval'
DEFAULT_UPDATE_INTERVAL = 10
MIN_UPDATE_INTERVAL = 1
MAX_UPDATE_INTERVAL = 300
# Below this, the options flow asks for confirmation and a warning is logged.
RECOMMENDED_MIN_UPDATE_INTERVAL = 5
