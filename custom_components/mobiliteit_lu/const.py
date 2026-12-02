"""Constants for the Mobiliteit.lu integration."""

DOMAIN = "mobiliteit_lu"

API_BASE_URL = "https://cdt.hafas.de/opendata/apiserver"

# Config entry data
CONF_STOP_ID = "stop_id"
CONF_STOP_NAME = "stop_name"
CONF_QUERY = "query"

# Options (editable after setup)
CONF_LINES = "lines"
CONF_DIRECTIONS = "directions"
CONF_CATEGORIES = "categories"
CONF_COUNT = "count"
CONF_SCAN_INTERVAL = "scan_interval"

DEFAULT_COUNT = 5
DEFAULT_SCAN_INTERVAL = 60  # seconds
MIN_SCAN_INTERVAL = 30
MAX_SCAN_INTERVAL = 600

# Look-ahead window (minutes) requested from the API.
DEFAULT_DURATION = 240
# When filters are active we must fetch more journeys, because the API
# truncates *before* our client-side filtering.
FILTERED_MAX_JOURNEYS = 100
# Used by the config flow to discover the lines/directions served by a stop.
DISCOVERY_MAX_JOURNEYS = 150

NEARBY_RADIUS_M = 1500
MAX_STOP_RESULTS = 40

# The dataset only exposes `location.nearbystops` and `departureBoard`
# (there is no `location.name`). Stop search by name is therefore done locally
# on the full list of stops, downloaded with one big nearbystops request.
STOP_TYPE = "SE"  # "S" returns nothing on this API
ALL_STOPS_LAT = 49.77723
ALL_STOPS_LON = 6.09528
ALL_STOPS_RADIUS_M = 100000
ALL_STOPS_MAX = 5000
ALL_STOPS_TIMEOUT = 120  # seconds (the answer is ~12 MB)
STOPS_CACHE_TTL = 24 * 3600  # seconds
