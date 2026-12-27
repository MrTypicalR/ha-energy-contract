"""Constants of the Energy Contract integration."""

from __future__ import annotations

DOMAIN = "energy_contract"
SUBENTRY_TARIFF = "tariff"

CONF_TARIFF_ENTITY = "tariff_entity"
CONF_LOW_VALUE = "low_value"
CONF_COST_ENTITIES = "cost_entities"
CONF_GAS_COST_ENTITIES = "gas_cost_entities"

DEFAULT_NAME = "Energy contract"
DEFAULT_LOW_VALUE = "1"

# Sections of the tariff sheet form, and the fields in each.
SECTIONS: dict[str, tuple[str, ...]] = {
    "electricity": ("electricity_normal", "electricity_low", "electricity_single"),
    "return": ("return_compensation", "return_costs", "netting"),
    "gas": ("gas",),
    "fixed": (
        "electricity_delivery_day",
        "electricity_delivery_month",
        "electricity_grid_day",
        "gas_delivery_day",
        "gas_delivery_month",
        "gas_grid_day",
        "tax_reduction_day",
    ),
}
