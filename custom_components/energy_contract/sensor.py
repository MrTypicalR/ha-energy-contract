"""Sensors: today's prices for the Energy dashboard, the fixed costs and the tariff sheet in force."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription
from homeassistant.const import UnitOfEnergy, UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import tariffs
from .const import DOMAIN
from .contract import ContractConfigEntry, EnergyContract

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class ContractSensorDescription(SensorEntityDescription):
    """A sensor, its unit after the currency, and where its value comes from."""

    value_fn: Callable[[EnergyContract], Any]
    per: str | None = None  # unit after "<currency>/"; None for an amount of money
    attributes_fn: Callable[[EnergyContract], dict[str, Any]] | None = None


def _as_date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def _sheet_attributes(contract: EnergyContract) -> dict[str, Any]:
    prices = contract.prices() or {}
    return {key: prices[key] for key in ("name", *tariffs.NUMBERS, tariffs.NETTING) if key in prices}


SENSORS: tuple[ContractSensorDescription, ...] = (
    ContractSensorDescription(
        key="electricity_price",
        translation_key="electricity_price",
        per=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=5,
        value_fn=lambda c: c.electricity_price(),
    ),
    ContractSensorDescription(
        key="return_price",
        translation_key="return_price",
        per=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=5,
        value_fn=lambda c: c.return_price(),
    ),
    ContractSensorDescription(
        key="gas_price",
        translation_key="gas_price",
        per=UnitOfVolume.CUBIC_METERS,
        suggested_display_precision=5,
        value_fn=lambda c: c.gas_price(),
    ),
    ContractSensorDescription(
        key="fixed_costs_per_day",
        translation_key="fixed_costs_per_day",
        per="d",
        suggested_display_precision=2,
        value_fn=lambda c: c.fixed_per_day(),
    ),
    ContractSensorDescription(
        key="fixed_costs_this_month",
        translation_key="fixed_costs_this_month",
        device_class=SensorDeviceClass.MONETARY,
        suggested_display_precision=2,
        value_fn=lambda c: c.fixed_this_month(),
    ),
    ContractSensorDescription(
        key="tariff_sheet",
        translation_key="tariff_sheet",
        device_class=SensorDeviceClass.DATE,
        value_fn=lambda c: _as_date((c.prices() or {}).get("valid_from")),
        attributes_fn=_sheet_attributes,
    ),
    ContractSensorDescription(
        key="next_tariff_change",
        translation_key="next_tariff_change",
        device_class=SensorDeviceClass.DATE,
        value_fn=lambda c: _as_date(c.next_change()),
    ),
)

COSTS_THIS_MONTH = ContractSensorDescription(
    key="costs_this_month",
    translation_key="costs_this_month",
    device_class=SensorDeviceClass.MONETARY,
    suggested_display_precision=2,
    value_fn=lambda c: c.costs_this_month(),
)

SPLIT_COSTS: tuple[ContractSensorDescription, ...] = (
    ContractSensorDescription(
        key="electricity_costs_this_month",
        translation_key="electricity_costs_this_month",
        device_class=SensorDeviceClass.MONETARY,
        suggested_display_precision=2,
        value_fn=lambda c: c.electricity_costs_this_month(),
    ),
    ContractSensorDescription(
        key="gas_costs_this_month",
        translation_key="gas_costs_this_month",
        device_class=SensorDeviceClass.MONETARY,
        suggested_display_precision=2,
        value_fn=lambda c: c.gas_costs_this_month(),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ContractConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """The sensors of the contract. Costs this month needs cost sensors, its split needs gas cost sensors."""
    contract = entry.runtime_data
    descriptions = list(SENSORS)
    if contract.cost_entities:
        descriptions.append(COSTS_THIS_MONTH)
    if contract.gas_cost_entities:
        descriptions.extend(SPLIT_COSTS)
    async_add_entities(ContractSensor(contract, d) for d in descriptions)


class ContractSensor(SensorEntity):
    """A value of the energy contract."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    entity_description: ContractSensorDescription

    def __init__(self, contract: EnergyContract, description: ContractSensorDescription) -> None:
        """Bind the sensor to the contract."""
        self.entity_description = description
        self._contract = contract
        entry = contract.entry
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            entry_type=DeviceEntryType.SERVICE,
            manufacturer="Energy Contract",
            model="Tariff sheets",
        )
        currency = contract.hass.config.currency
        if description.per:
            self._attr_native_unit_of_measurement = f"{currency}/{description.per}"
        elif description.device_class == SensorDeviceClass.MONETARY:
            self._attr_native_unit_of_measurement = currency

    @property
    def native_value(self) -> Any:
        """The value of today."""
        return self.entity_description.value_fn(self._contract)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """The prices in force, on the tariff sheet sensor."""
        fn = self.entity_description.attributes_fn
        return fn(self._contract) if fn else None

    async def async_added_to_hass(self) -> None:
        """Update at midnight and when the tariff or a cost sensor changes."""
        self.async_on_remove(self._contract.async_add_listener(self.async_write_ha_state))
