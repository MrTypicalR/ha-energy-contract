"""The contract of one entry: its tariff sheets, the tariff sensor of the meter and the cost sensors."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_change
from homeassistant.util import dt as dt_util

from . import tariffs
from .const import (
    CONF_COST_ENTITIES,
    CONF_GAS_COST_ENTITIES,
    CONF_LOW_VALUE,
    CONF_TARIFF_ENTITY,
    DEFAULT_LOW_VALUE,
    SUBENTRY_TARIFF,
)

type ContractConfigEntry = ConfigEntry[EnergyContract]


def entry_setting(entry: ConfigEntry, key: str, default: Any = None) -> Any:
    """A setting from the options, or from the setup when it was never changed."""
    if key in entry.options:
        return entry.options[key]
    return entry.data.get(key, default)


class EnergyContract:
    """Works out the prices and fixed costs of today."""

    def __init__(self, hass: HomeAssistant, entry: ContractConfigEntry) -> None:
        """Read the tariff sheets and settings of the entry."""
        self.hass = hass
        self.entry = entry
        self.sheets = [
            tariffs.clean_sheet(sub.data)
            for sub in entry.subentries.values()
            if sub.subentry_type == SUBENTRY_TARIFF
        ]
        self.tariff_entity: str | None = entry_setting(entry, CONF_TARIFF_ENTITY) or None
        self.low_value = str(entry_setting(entry, CONF_LOW_VALUE, DEFAULT_LOW_VALUE))
        self.gas_cost_entities: list[str] = list(entry_setting(entry, CONF_GAS_COST_ENTITIES, []) or [])
        # A gas cost sensor counts once, also when it is not among the cost sensors.
        self.cost_entities: list[str] = list(
            dict.fromkeys([*(entry_setting(entry, CONF_COST_ENTITIES, []) or []), *self.gas_cost_entities])
        )
        self._listeners: list[Callable[[], None]] = []

    @callback
    def async_start(self) -> CALLBACK_TYPE:
        """Update at midnight and when the tariff or a cost sensor changes. Returns the function that stops it."""
        unsubs = [async_track_time_change(self.hass, self._async_midnight, hour=0, minute=0, second=1)]
        watched = [e for e in [self.tariff_entity, *self.cost_entities] if e]
        if watched:
            unsubs.append(async_track_state_change_event(self.hass, watched, self._async_state_changed))

        @callback
        def stop() -> None:
            for unsub in unsubs:
                unsub()

        return stop

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> CALLBACK_TYPE:
        """Call listener after every change; returns the function that stops it."""
        self._listeners.append(listener)

        @callback
        def remove() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return remove

    @callback
    def _notify(self) -> None:
        for listener in list(self._listeners):
            listener()

    @callback
    def _async_midnight(self, now: datetime) -> None:
        self._notify()

    @callback
    def _async_state_changed(self, event: Event[EventStateChangedData]) -> None:
        self._notify()

    # ---- values ----
    @staticmethod
    def today() -> str:
        """Today in the time zone of Home Assistant."""
        return dt_util.now().date().isoformat()

    def prices(self) -> dict[str, Any] | None:
        """The prices of today."""
        return tariffs.effective(self.sheets, self.today())

    def low(self) -> bool | None:
        """Whether the low tariff runs now. None without a tariff sensor; normal when the sensor has no value."""
        if not self.tariff_entity:
            return None
        state = self.hass.states.get(self.tariff_entity)
        return state is not None and state.state == self.low_value

    def electricity_price(self) -> float | None:
        """Price per kWh right now."""
        return tariffs.electricity_price(self.prices(), self.low())

    def return_price(self) -> float | None:
        """What a returned kWh is worth right now."""
        return tariffs.return_price(self.prices(), self.low())

    def gas_price(self) -> float | None:
        """Price per m³."""
        prices = self.prices()
        return None if prices is None else prices.get("gas")

    def fixed_per_day(self) -> float | None:
        """Fixed costs of today."""
        return tariffs.fixed_per_day(self.prices(), self.today())

    def fixed_this_month(self) -> float | None:
        """Fixed costs from the 1st up to and including today."""
        return tariffs.fixed_month_to_date(self.sheets, self.today())

    def costs_this_month(self) -> float | None:
        """Fixed costs this month plus the cost sensors (for example monthly meters on the Energy cost sensors)."""
        return self._with_sensors(self.fixed_this_month(), self.cost_entities)

    def gas_costs_this_month(self) -> float | None:
        """The part of Costs this month that is for gas: its fixed costs plus the gas cost sensors."""
        fixed = tariffs.fixed_month_to_date(self.sheets, self.today(), tariffs.gas_fixed_per_day)
        return self._with_sensors(fixed, self.gas_cost_entities)

    def electricity_costs_this_month(self) -> float | None:
        """The rest of Costs this month, so electricity and gas always add up to the total."""
        total, gas = self.costs_this_month(), self.gas_costs_this_month()
        return None if total is None or gas is None else round(total - gas, 2)

    def _with_sensors(self, fixed: float | None, entity_ids: list[str]) -> float | None:
        """An amount plus the values of cost sensors. None when one of them has no value."""
        if fixed is None:
            return None
        total = fixed
        for entity_id in entity_ids:
            state = self.hass.states.get(entity_id)
            if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
                return None
            try:
                total += float(state.state)
            except ValueError:
                return None
        return round(total, 2)

    def next_change(self) -> str | None:
        """The date of the next tariff sheet."""
        return tariffs.next_change(self.sheets, self.today())
