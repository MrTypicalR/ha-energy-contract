# Energy Contract for Home Assistant

<img src="custom_components/energy_contract/brand/icon.png" alt="Energy Contract icon" width="96" align="right">

All the tariffs of your energy contract in one place, each with the date it starts. Home Assistant switches to new
prices by itself on that date, so the Energy dashboard and your cost sensors are always right.

## How it works

You add **tariff sheets** to the integration: the prices that start on a date. A sheet does not need every price;
what it leaves empty carries on from the sheets before it. So the supplier's contract can be one sheet, and the
network operator's new grid costs on 1 January another sheet with only those two amounts. You can add next year's
sheet as soon as the prices are known.

A sheet can hold:

- **Electricity** per kWh: normal, low and single tariff.
- **Returned electricity**: compensation and costs per kWh, and whether netting applies. With netting a returned kWh
  is worth the electricity price, without it the compensation; both minus the return costs.
- **Gas** per m³.
- **Fixed costs**: fixed delivery costs (per day or per month), grid costs per day, and the energy tax reduction per
  day. A monthly amount is spread over the days of the month.

## Sensors

| Sensor | What it shows |
| --- | --- |
| Electricity price | Price per kWh right now, following the tariff sensor of your meter (normal or low). |
| Return price | What a returned kWh is worth right now. |
| Gas price | Price per m³. |
| Fixed costs per day | The fixed costs of today, minus the tax reduction. |
| Fixed costs this month | Fixed costs from the 1st up to and including today, each day with its own prices. |
| Costs this month | Fixed costs plus the cost sensors you choose, such as monthly meters on the Energy cost sensors. Only when you choose cost sensors. |
| Electricity costs this month | The part of Costs this month that is for electricity, minus the tax reduction. Only when you choose gas cost sensors. |
| Gas costs this month | The part of Costs this month that is for gas. Only when you choose gas cost sensors. |
| Tariff sheet | The date of the sheet in force; the prices in force are in its attributes. |
| Next tariff change | The date of the next sheet. |

Use Electricity price, Return price and Gas price as the prices in the Energy dashboard (Settings > Dashboards >
Energy, "Use an entity with current price").

## Installation

With the Home Assistant Marketplace: add this repository as a custom repository (category Integration), download
Energy Contract and restart Home Assistant.
By hand: copy `custom_components/energy_contract` to the `custom_components` folder and restart.

Then add the integration (Settings > Devices & services > Add integration > Energy Contract):

- **Tariff sensor of the meter**: the sensor that says which tariff runs, such as the electricity tariff of a P1
  meter. Leave it empty for a single tariff.
- **Value for the low tariff**: the state of that sensor during the low tariff, usually `1`.
- **Cost sensors** (optional): sensors with this month's usage costs.
- **Gas cost sensors** (optional): which of those are for gas. Electricity and gas always add up to Costs this month.

Then open the integration and choose **Add tariff sheet**. Change a sheet with its three dots > Reconfigure.

## Development

- `tariffs.py` holds the arithmetic without Home Assistant; `python tests/test_tariffs.py` tests it.
- `tests/test_integration.py` runs in a real Home Assistant with `pytest-homeassistant-custom-component`
  (Linux; see the GitHub workflow).

## License

[MIT](LICENSE)
