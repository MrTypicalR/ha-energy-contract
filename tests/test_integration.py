"""Tests in a real Home Assistant, with pytest-homeassistant-custom-component. They run on Linux (GitHub Actions)."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.config_entries import ConfigEntryState, ConfigSubentryData
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.energy_contract.const import DOMAIN

TARIFF = "sensor.meter_tariff"
TODAY = dt_util.now().date()
START = (TODAY - timedelta(days=40)).isoformat()
LATER = (TODAY + timedelta(days=10)).isoformat()

CONTRACT = {
    "valid_from": START,
    "name": "Contract",
    "electricity_normal": 0.30,
    "electricity_low": 0.32,
    "return_costs": 0.10,
    "return_compensation": 0.15,
    "netting": "on",
    "gas": 1.40,
    "electricity_grid_day": 1.30,
    "tax_reduction_day": 1.70,
}


def sensor(hass: HomeAssistant, key: str):
    return hass.states.get(f"sensor.energy_contract_{key}")


async def setup_contract(hass: HomeAssistant, sheets=(CONTRACT,), **data) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Energy contract",
        data={"tariff_entity": TARIFF, "low_value": "1", "cost_entities": [], **data},
        subentries_data=[
            ConfigSubentryData(data=dict(s), subentry_type="tariff", title=s["valid_from"], unique_id=None)
            for s in sheets
        ],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return entry


async def test_config_flow(hass: HomeAssistant) -> None:
    """The flow saves the settings; a second contract is refused."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Energiecontract", "tariff_entity": TARIFF, "low_value": " 1 "}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Energiecontract"
    assert result["data"] == {"tariff_entity": TARIFF, "low_value": "1", "cost_entities": [], "gas_cost_entities": []}
    await hass.async_block_till_done()
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.ABORT


async def test_prices_follow_the_tariff(hass: HomeAssistant) -> None:
    """Low and normal tariff, netting, gas and the fixed costs."""
    hass.states.async_set(TARIFF, "1")
    await setup_contract(hass)
    assert float(sensor(hass, "electricity_price").state) == 0.32
    assert sensor(hass, "electricity_price").attributes["unit_of_measurement"] == "EUR/kWh"
    assert abs(float(sensor(hass, "return_price").state) - 0.22) < 1e-9
    assert float(sensor(hass, "gas_price").state) == 1.40
    assert sensor(hass, "gas_price").attributes["unit_of_measurement"] == "EUR/m³"
    assert abs(float(sensor(hass, "fixed_costs_per_day").state) - (-0.40)) < 1e-9
    assert float(sensor(hass, "fixed_costs_this_month").state) == round(-0.40 * TODAY.day, 2)
    assert sensor(hass, "tariff_sheet").state == START
    assert sensor(hass, "tariff_sheet").attributes["name"] == "Contract"
    assert sensor(hass, "next_tariff_change").state == "unknown"
    assert sensor(hass, "costs_this_month") is None

    hass.states.async_set(TARIFF, "2")
    await hass.async_block_till_done()
    assert float(sensor(hass, "electricity_price").state) == 0.30
    hass.states.async_set(TARIFF, "unavailable")
    await hass.async_block_till_done()
    assert float(sensor(hass, "electricity_price").state) == 0.30


async def test_next_sheet_and_costs(hass: HomeAssistant) -> None:
    """A later sheet shows as the next change; cost sensors are added to the fixed costs."""
    hass.states.async_set(TARIFF, "2")
    hass.states.async_set("sensor.power_costs", "40.5")
    hass.states.async_set("sensor.gas_costs", "10")
    later = {"valid_from": LATER, "electricity_grid_day": 1.5, "netting": "off"}
    await setup_contract(hass, (CONTRACT, later), cost_entities=["sensor.power_costs", "sensor.gas_costs"])
    assert sensor(hass, "next_tariff_change").state == LATER
    fixed = float(sensor(hass, "fixed_costs_this_month").state)
    assert float(sensor(hass, "costs_this_month").state) == round(fixed + 50.5, 2)
    assert sensor(hass, "gas_costs_this_month") is None
    hass.states.async_set("sensor.gas_costs", "unavailable")
    await hass.async_block_till_done()
    assert sensor(hass, "costs_this_month").state == "unknown"


async def test_split_costs(hass: HomeAssistant) -> None:
    """With gas cost sensors the costs are split; electricity and gas add up to the total."""
    hass.states.async_set("sensor.power_costs", "40.5")
    hass.states.async_set("sensor.gas_costs", "10")
    sheet = {**CONTRACT, "gas_grid_day": 0.5}
    entry = await setup_contract(
        hass, (sheet,), cost_entities=["sensor.power_costs", "sensor.gas_costs"], gas_cost_entities=["sensor.gas_costs"]
    )
    gas = float(sensor(hass, "gas_costs_this_month").state)
    electricity = float(sensor(hass, "electricity_costs_this_month").state)
    assert gas == round(0.5 * TODAY.day + 10, 2)
    assert electricity == round(-0.40 * TODAY.day + 40.5, 2)
    assert round(gas + electricity, 2) == float(sensor(hass, "costs_this_month").state)
    assert sensor(hass, "gas_costs_this_month").attributes["unit_of_measurement"] == "EUR"

    hass.states.async_set("sensor.gas_costs", "11")
    await hass.async_block_till_done()
    assert float(sensor(hass, "gas_costs_this_month").state) == round(gas + 1, 2)
    assert float(sensor(hass, "electricity_costs_this_month").state) == electricity
    hass.states.async_set("sensor.gas_costs", "unavailable")
    await hass.async_block_till_done()
    for key in ("costs_this_month", "electricity_costs_this_month", "gas_costs_this_month"):
        assert sensor(hass, key).state == "unknown"

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"low_value": "1", "gas_cost_entities": ["sensor.gas_costs"]}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    hass.states.async_set("sensor.gas_costs", "3")
    await hass.async_block_till_done()
    assert float(sensor(hass, "gas_costs_this_month").state) == round(0.5 * TODAY.day + 3, 2)
    assert float(sensor(hass, "electricity_costs_this_month").state) == round(-0.40 * TODAY.day, 2)


async def test_no_sheets(hass: HomeAssistant) -> None:
    """Without tariff sheets the prices are unknown."""
    await setup_contract(hass, ())
    assert sensor(hass, "electricity_price").state == "unknown"
    assert sensor(hass, "fixed_costs_this_month").state == "unknown"


async def test_add_and_change_a_sheet(hass: HomeAssistant) -> None:
    """The tariff sheet form, with its sections; the sensors follow after the reload."""
    hass.states.async_set(TARIFF, "2")
    entry = await setup_contract(hass, ())
    result = await hass.config_entries.subentries.async_init((entry.entry_id, "tariff"), context={"source": "user"})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"valid_from": START, "electricity": {}, "return": {}, "gas": {}, "fixed": {}}
    )
    assert result["errors"] == {"base": "no_prices"}
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {
            "valid_from": START,
            "name": "Supplier",
            "electricity": {"electricity_normal": 0.28, "electricity_low": 0.26},
            "return": {"netting": "off", "return_compensation": 0.05},
            "gas": {"gas": 1.2},
            "fixed": {"gas_delivery_month": 9.3},
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert float(sensor(hass, "electricity_price").state) == 0.28
    assert float(sensor(hass, "return_price").state) == 0.05

    subentry_id = next(iter(entry.subentries))
    assert entry.subentries[subentry_id].title == f"{START} Supplier"
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "tariff"), context={"source": "reconfigure", "subentry_id": subentry_id}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {
            "valid_from": START,
            "name": "Supplier",
            "electricity": {"electricity_normal": 0.29, "electricity_low": 0.26},
            "return": {"netting": "off", "return_compensation": 0.05},
            "gas": {"gas": 1.2},
            "fixed": {"gas_delivery_month": 9.3},
        },
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert float(sensor(hass, "electricity_price").state) == 0.29


async def test_options(hass: HomeAssistant) -> None:
    """Without a tariff sensor the single tariff counts."""
    entry = await setup_contract(hass, ({**CONTRACT, "electricity_single": 0.31},))
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"low_value": "1"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert float(sensor(hass, "electricity_price").state) == 0.31
