"""Energy Contract: all tariffs with the dates they start, as price sensors for the Energy dashboard."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .contract import ContractConfigEntry, EnergyContract

PLATFORMS: list[Platform] = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: ContractConfigEntry) -> bool:
    """Set up the contract and its sensors."""
    contract = EnergyContract(hass, entry)
    entry.runtime_data = contract
    entry.async_on_unload(contract.async_start())
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def _async_reload(hass: HomeAssistant, entry: ContractConfigEntry) -> None:
    """A tariff sheet or a setting changed."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ContractConfigEntry) -> bool:
    """Unload the sensors."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
