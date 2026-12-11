"""Sensors for llama-swap."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfInformation
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import LlamaSwapConfigEntry, LlamaSwapCoordinator, LlamaSwapData
from .entity import LlamaSwapEntity

PARALLEL_UPDATES = 0

TOKENS = "tokens"
TOKENS_PER_SECOND = "tokens/s"


def _p50(histogram: str) -> Callable[[LlamaSwapData], float | None]:
    def get(d: LlamaSwapData) -> float | None:
        value = (d.stats.get(histogram) or {}).get("p50")
        return round(value, 1) if value is not None else None

    return get


def _memory_used_pct(d: LlamaSwapData) -> float | None:
    total = d.metrics.get("llamaswap_memory_total_bytes")
    avail = d.metrics.get("llamaswap_memory_available_bytes")
    if not total or avail is None:
        return None
    return round((total - avail) / total * 100, 1)


def _active_model(d: LlamaSwapData) -> str:
    active = d.active_models
    if not active:
        return "none"
    return ", ".join(m.get("name") or m["id"] for m in active)


@dataclass(frozen=True, kw_only=True)
class LlamaSwapSensorDescription(SensorEntityDescription):
    value_fn: Callable[[LlamaSwapData], Any]
    attrs_fn: Callable[[LlamaSwapData], dict[str, Any]] | None = None


SENSORS: tuple[LlamaSwapSensorDescription, ...] = (
    LlamaSwapSensorDescription(
        key="active_model",
        value_fn=_active_model,
        attrs_fn=lambda d: {
            "models": [
                {"id": m["id"], "name": m.get("name"), "state": m.get("state")}
                for m in d.active_models
            ],
            "paused": d.paused,
        },
    ),
    LlamaSwapSensorDescription(
        key="total_requests",
        native_unit_of_measurement="requests",
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda d: d.stats.get("total_requests"),
    ),
    LlamaSwapSensorDescription(
        key="input_tokens",
        native_unit_of_measurement=TOKENS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda d: d.stats.get("total_input_tokens"),
    ),
    LlamaSwapSensorDescription(
        key="output_tokens",
        native_unit_of_measurement=TOKENS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda d: d.stats.get("total_output_tokens"),
    ),
    LlamaSwapSensorDescription(
        key="cache_tokens",
        native_unit_of_measurement=TOKENS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_registry_enabled_default=False,
        value_fn=lambda d: d.stats.get("total_cache_tokens"),
    ),
    LlamaSwapSensorDescription(
        key="prompt_speed",
        native_unit_of_measurement=TOKENS_PER_SECOND,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_p50("prompt_histogram"),
    ),
    LlamaSwapSensorDescription(
        key="generation_speed",
        native_unit_of_measurement=TOKENS_PER_SECOND,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_p50("gen_histogram"),
    ),
    LlamaSwapSensorDescription(
        key="memory_used",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_memory_used_pct,
    ),
    LlamaSwapSensorDescription(
        key="swap_used",
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.GIBIBYTES,
        suggested_display_precision=1,
        device_class=SensorDeviceClass.DATA_SIZE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda d: d.metrics.get("llamaswap_swap_used_bytes"),
    ),
    LlamaSwapSensorDescription(
        key="load_1m",
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.metrics.get("llamaswap_load_average_1m"),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LlamaSwapConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(LlamaSwapSensor(coordinator, desc) for desc in SENSORS)


class LlamaSwapSensor(LlamaSwapEntity, SensorEntity):
    entity_description: LlamaSwapSensorDescription

    def __init__(
        self, coordinator: LlamaSwapCoordinator, description: LlamaSwapSensorDescription
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.attrs_fn is None:
            return None
        return self.entity_description.attrs_fn(self.coordinator.data)
