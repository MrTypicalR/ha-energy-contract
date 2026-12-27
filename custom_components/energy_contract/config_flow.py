"""Setting up Energy Contract, its options, and the tariff sheets (subentries)."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers.selector import (
    DateSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)

from . import tariffs
from .const import (
    CONF_COST_ENTITIES,
    CONF_GAS_COST_ENTITIES,
    CONF_LOW_VALUE,
    CONF_TARIFF_ENTITY,
    DEFAULT_LOW_VALUE,
    DEFAULT_NAME,
    DOMAIN,
    SECTIONS,
    SUBENTRY_TARIFF,
)
from .contract import entry_setting


def _settings_fields() -> dict[Any, Any]:
    return {
        vol.Optional(CONF_TARIFF_ENTITY): EntitySelector(EntitySelectorConfig(domain="sensor")),
        vol.Required(CONF_LOW_VALUE, default=DEFAULT_LOW_VALUE): TextSelector(),
        vol.Optional(CONF_COST_ENTITIES): EntitySelector(EntitySelectorConfig(domain="sensor", multiple=True)),
        vol.Optional(CONF_GAS_COST_ENTITIES): EntitySelector(EntitySelectorConfig(domain="sensor", multiple=True)),
    }


def _settings(user_input: dict[str, Any]) -> dict[str, Any]:
    return {
        CONF_TARIFF_ENTITY: user_input.get(CONF_TARIFF_ENTITY) or "",
        CONF_LOW_VALUE: str(user_input.get(CONF_LOW_VALUE) or DEFAULT_LOW_VALUE).strip(),
        CONF_COST_ENTITIES: list(user_input.get(CONF_COST_ENTITIES) or []),
        CONF_GAS_COST_ENTITIES: list(user_input.get(CONF_GAS_COST_ENTITIES) or []),
    }


class EnergyContractConfigFlow(ConfigFlow, domain=DOMAIN):
    """One energy contract per Home Assistant; the tariff sheets are added to it afterwards."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for a name, the tariff sensor of the meter and the cost sensors."""
        if user_input is not None:
            return self.async_create_entry(
                title=str(user_input.get(CONF_NAME) or "").strip() or DEFAULT_NAME, data=_settings(user_input)
            )
        schema = vol.Schema({vol.Required(CONF_NAME, default=DEFAULT_NAME): TextSelector(), **_settings_fields()})
        return self.async_show_form(step_id="user", data_schema=schema)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """The settings of the contract."""
        return EnergyContractOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(cls, config_entry: ConfigEntry) -> dict[str, type[ConfigSubentryFlow]]:
        """Tariff sheets."""
        return {SUBENTRY_TARIFF: TariffSheetFlow}


class EnergyContractOptionsFlow(OptionsFlow):
    """The tariff sensor and the cost sensors."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show and save the settings."""
        if user_input is not None:
            return self.async_create_entry(data=_settings(user_input))
        current = {
            key: entry_setting(self.config_entry, key)
            for key in (CONF_TARIFF_ENTITY, CONF_LOW_VALUE, CONF_COST_ENTITIES, CONF_GAS_COST_ENTITIES)
            if entry_setting(self.config_entry, key)
        }
        return self.async_show_form(
            step_id="init", data_schema=self.add_suggested_values_to_schema(vol.Schema(_settings_fields()), current)
        )


def _number(unit: str | None) -> NumberSelector:
    config = NumberSelectorConfig(min=-100, max=1000, step="any", mode=NumberSelectorMode.BOX)
    if unit:
        config["unit_of_measurement"] = unit
    return NumberSelector(config)


_UNITS = {
    "electricity_normal": "€/kWh",
    "electricity_low": "€/kWh",
    "electricity_single": "€/kWh",
    "return_compensation": "€/kWh",
    "return_costs": "€/kWh",
    "gas": "€/m³",
}


def _sheet_schema() -> vol.Schema:
    fields: dict[Any, Any] = {
        vol.Required("valid_from"): DateSelector(),
        vol.Optional("name"): TextSelector(),
    }
    for name, keys in SECTIONS.items():
        inner: dict[Any, Any] = {}
        for key in keys:
            if key == tariffs.NETTING:
                inner[vol.Optional(key)] = SelectSelector(
                    SelectSelectorConfig(options=["on", "off"], mode=SelectSelectorMode.LIST, translation_key="netting")
                )
            else:
                inner[vol.Optional(key)] = _number(_UNITS.get(key))
        fields[vol.Required(name)] = section(vol.Schema(inner), {"collapsed": False})
    return vol.Schema(fields)


def _flatten(user_input: dict[str, Any]) -> dict[str, Any]:
    flat = {k: v for k, v in user_input.items() if k not in SECTIONS}
    for name in SECTIONS:
        flat.update(user_input.get(name) or {})
    return tariffs.clean_sheet(flat)


def _nest(sheet: dict[str, Any]) -> dict[str, Any]:
    nested: dict[str, Any] = {k: sheet[k] for k in ("valid_from", "name") if k in sheet}
    for name, keys in SECTIONS.items():
        nested[name] = {k: sheet[k] for k in keys if k in sheet}
    return nested


def _title(sheet: dict[str, Any]) -> str:
    return f"{sheet['valid_from']} {sheet['name']}" if sheet.get("name") else sheet["valid_from"]


class TariffSheetFlow(ConfigSubentryFlow):
    """Add or change a tariff sheet: the prices that start on a date. Empty fields carry on from earlier sheets."""

    def _check(self, user_input: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
        sheet = _flatten(user_input)
        errors: dict[str, str] = {}
        if not sheet["valid_from"]:
            errors["valid_from"] = "invalid_date"
        elif not any(k in sheet for k in (*tariffs.NUMBERS, tariffs.NETTING)):
            errors["base"] = "no_prices"
        return sheet, errors

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """A new tariff sheet."""
        errors: dict[str, str] = {}
        if user_input is not None:
            sheet, errors = self._check(user_input)
            if not errors:
                return self.async_create_entry(title=_title(sheet), data=sheet)
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(_sheet_schema(), user_input or {}),
            errors=errors,
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Change a tariff sheet."""
        subentry = self._get_reconfigure_subentry()
        errors: dict[str, str] = {}
        if user_input is not None:
            sheet, errors = self._check(user_input)
            if not errors:
                return self.async_update_and_abort(self._get_entry(), subentry, title=_title(sheet), data=sheet)
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(_sheet_schema(), user_input or _nest(dict(subentry.data))),
            errors=errors,
        )
