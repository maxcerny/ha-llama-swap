"""Constants for the llama-swap integration."""

from datetime import timedelta

DOMAIN = "llama_swap"

CONF_API_KEY = "api_key"

# Stats, metrics and the running list are polled; pause and model state are
# pushed over the event stream, so the poll can be slow.
SCAN_INTERVAL = timedelta(seconds=30)

# Delay before reconnecting the event stream after it drops.
EVENTS_RECONNECT_DELAY = 10
