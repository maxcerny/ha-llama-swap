# llama-swap for Home Assistant

Custom integration for a [llama-swap](https://github.com/mostlygeek/llama-swap) server.

Entities (one "llama-swap" service device):

| Entity | What it does |
|---|---|
| `switch.llama_swap_inference` | Off = paused (`POST /api/models/pause`: unloads everything, rejects requests). On = resumed. |
| `switch.llama_swap_<model>` | One per configured model, discovered automatically. On loads it, off unloads it. Unlisted models start disabled. |
| `select.llama_swap_profile` | Active profile; only created once llama-swap has profiles. |
| `button.llama_swap_unload_all_models` | Unload every model (next request loads one again). |
| `sensor.llama_swap_active_model` | Loaded model name(s) or `none`. |
| `sensor.llama_swap_requests`, `_input_tokens`, `_output_tokens`, `_cached_tokens` | Totals from `/api/metrics/stats`. |
| `sensor.llama_swap_prompt_speed`, `_generation_speed` | Median tokens/s. |
| `sensor.llama_swap_memory_used`, `_swap_used`, `_load_1m` | Host metrics from `/metrics`. |

Pause, model and profile state are pushed live over `/api/events`; stats and
host metrics are polled every 30 s.

## Install

### Through HACS (Marketplace)

1. In Home Assistant open **Marketplace** (HACS) → ⋮ → **Custom repositories**.
2. Add `https://github.com/maxcerny/ha-llama-swap` with type **Integration**.
3. Find **llama-swap** in the list, download it, and restart Home Assistant.

### Manually

Copy `custom_components/llama_swap` into `/config/custom_components/` and
restart Home Assistant.

## Set up

Settings → Devices & services → Add integration → **llama-swap**, and enter the
URL (e.g. `http://192.168.1.10:8888`). The API key is only needed if llama-swap
has `apiKeys` set.
