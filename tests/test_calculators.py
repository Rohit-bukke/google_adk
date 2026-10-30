"""Golden tests for core calculators with hand-computed expected values.

Validates that math is 100% deterministic, handles synonyms, and prevents LLM math errors.
"""

import pytest
from core.calculators import (
    calculate_travel_emissions,
    calculate_electricity_emissions,
    calculate_appliance_emissions,
    calculate_food_emissions,
    calculate_waste_emissions,
)
from core.factors import list_supported_options


def test_bus_travel_golden_example():
    """Validates: 12 km by bus = 12 * 0.054 = 0.648 kg CO2e."""
    result = calculate_travel_emissions(mode="bus", distance_km=12.0)
    assert result["status"] == "success"
    assert result["mode"] == "bus"
    assert result["input_distance_km"] == 12.0
    assert result["kg_co2e"] == 0.648
    assert result["factor"] == 0.054
    assert "ARAI" in result["source"]


def test_ac_appliance_golden_example():
    """Validates: 4 hours of AC = 4 * 1.5 kW = 6.0 kWh * 0.716 = 4.296 kg CO2e."""
    result = calculate_appliance_emissions(appliance="ac", hours=4.0)
    assert result["status"] == "success"
    assert result["appliance"] == "ac"
    assert result["hours"] == 4.0
    assert result["kwh"] == 6.0
    assert result["kg_co2e"] == 4.296
    assert result["factor"] == 0.716
    assert "BEE" in result["source"]


def test_combined_user_prompt_total():
    """Validates the exact hackathon user prompt:
    'I travelled 12 km by bus today and used the AC for 4 hours.'
    Total must equal 0.648 + 4.296 = 4.944 kg CO2e.
    """
    bus_res = calculate_travel_emissions("bus", 12.0)
    ac_res = calculate_appliance_emissions("ac", 4.0)
    total_footprint = round(bus_res["kg_co2e"] + ac_res["kg_co2e"], 3)
    assert total_footprint == 4.944


def test_travel_synonyms_and_modes():
    # Metro / Train: 20 km * 0.035 = 0.70 kg CO2e
    metro_res = calculate_travel_emissions("metro", 20.0)
    assert metro_res["kg_co2e"] == 0.70

    # Auto rickshaw / tuktuk: 10 km * 0.068 = 0.68 kg CO2e
    auto_res = calculate_travel_emissions("tuk tuk", 10.0)
    assert auto_res["kg_co2e"] == 0.68

    # Walking: 5 km * 0.0 = 0.0 kg CO2e
    walk_res = calculate_travel_emissions("walking", 5.0)
    assert walk_res["kg_co2e"] == 0.0

    # Petrol car: 15 km * 0.145 = 2.175 kg CO2e
    car_res = calculate_travel_emissions("car", 15.0)
    assert car_res["kg_co2e"] == 2.175


def test_electricity_kwh():
    """Validates: 10 kWh * 0.716 = 7.16 kg CO2e."""
    result = calculate_electricity_emissions(kwh=10.0)
    assert result["status"] == "success"
    assert result["kwh"] == 10.0
    assert result["kg_co2e"] == 7.16


def test_food_emissions():
    # Chicken: 2 servings * 2.50 = 5.0 kg CO2e
    chicken_res = calculate_food_emissions("chicken curry", 2.0)
    assert chicken_res["status"] == "success"
    assert chicken_res["kg_co2e"] == 5.0

    # Vegan: 1 serving * 0.70 = 0.70 kg CO2e
    vegan_res = calculate_food_emissions("vegan", 1.0)
    assert vegan_res["kg_co2e"] == 0.70

    # Mutton: 1 serving * 6.80 = 6.80 kg CO2e
    mutton_res = calculate_food_emissions("mutton", 1.0)
    assert mutton_res["kg_co2e"] == 6.80


def test_waste_emissions():
    # Landfill mixed: 10 kg * 1.45 = 14.50 kg CO2e
    landfill_res = calculate_waste_emissions("landfill", 10.0)
    assert landfill_res["status"] == "success"
    assert landfill_res["kg_co2e"] == 14.50

    # Recycled plastic: 5 kg * -0.80 = -4.0 kg CO2e (avoided emissions)
    recycled_res = calculate_waste_emissions("recycled plastic", 5.0)
    assert recycled_res["status"] == "success"
    assert recycled_res["kg_co2e"] == -4.0


def test_input_validation_errors():
    # Negative distance
    neg_dist = calculate_travel_emissions("bus", -5.0)
    assert neg_dist["status"] == "error"
    assert "Invalid distance" in neg_dist["message"]

    # Unsupported transit mode
    unsupported_mode = calculate_travel_emissions("rocket", 100.0)
    assert unsupported_mode["status"] == "error"
    assert "Unsupported travel mode" in unsupported_mode["message"]
    assert "bus" in unsupported_mode["supported_modes"]

    # Zero hours for appliance
    zero_hrs = calculate_appliance_emissions("fan", 0)
    assert zero_hrs["status"] == "error"

    # Absurd hours (> 744 in a month)
    absurd_hrs = calculate_appliance_emissions("fan", 1000)
    assert absurd_hrs["status"] == "error"


def test_list_supported_options():
    options = list_supported_options()
    assert "travel_modes" in options
    assert "appliances" in options
    assert "food_types" in options
    assert "waste_types" in options
    assert "bus" in options["travel_modes"]
    assert "ac" in options["appliances"]
