"""Shared ML configuration: sensor schemas, physical bounds, and health bands."""

from __future__ import annotations

from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
ARTIFACTS_DIR = Path(__file__).resolve().parent / "artifacts"

ASSET_TYPES = ("chiller", "pump", "ahu")

HOLDOUT_ASSETS = {
    "chiller": "CH-03",
    "pump": "PU-03",
    "ahu": "AH-03",
}

SENSOR_COLUMNS: dict[str, list[str]] = {
    "chiller": [
        "ambient_temp_c",
        "load_pct",
        "chw_supply_temp_c",
        "chw_return_temp_c",
        "cw_in_temp_c",
        "cw_out_temp_c",
        "cw_flow_m3h",
        "evap_pressure_bar",
        "cond_pressure_bar",
        "evap_approach_c",
        "cond_approach_c",
        "superheat_c",
        "oil_temp_c",
        "vibration_mm_s",
        "power_kw",
    ],
    "pump": [
        "ambient_temp_c",
        "load_pct",
        "suction_pressure_bar",
        "discharge_pressure_bar",
        "flow_m3h",
        "motor_current_a",
        "power_kw",
        "vibration_mm_s",
        "bearing_temp_c",
        "seal_leak_ml_h",
    ],
    "ahu": [
        "ambient_temp_c",
        "load_pct",
        "supply_air_temp_c",
        "return_air_temp_c",
        "airflow_m3h",
        "filter_dp_pa",
        "chw_valve_pct",
        "fan_power_kw",
        "vibration_mm_s",
        "bearing_temp_c",
    ],
}

# Physical operating bounds used for server-side validation of obviously wrong readings
# (e.g. negative temperatures, negative flow, negative power, or negative vibration).
SENSOR_BOUNDS: dict[str, dict[str, tuple[float, float]]] = {
    "chiller": {
        "ambient_temp_c": (-10.0, 60.0),
        "load_pct": (0.0, 120.0),
        "chw_supply_temp_c": (0.0, 30.0),
        "chw_return_temp_c": (0.0, 40.0),
        "cw_in_temp_c": (0.0, 55.0),
        "cw_out_temp_c": (0.0, 65.0),
        "cw_flow_m3h": (0.0, 1000.0),
        "evap_pressure_bar": (0.0, 20.0),
        "cond_pressure_bar": (0.0, 35.0),
        "evap_approach_c": (-1.0, 25.0),
        "cond_approach_c": (-2.0, 25.0),
        "superheat_c": (0.0, 35.0),
        "oil_temp_c": (0.0, 120.0),
        "vibration_mm_s": (0.0, 50.0),
        "power_kw": (0.0, 1500.0),
    },
    "pump": {
        "ambient_temp_c": (-10.0, 60.0),
        "load_pct": (0.0, 120.0),
        "suction_pressure_bar": (0.0, 25.0),
        "discharge_pressure_bar": (0.0, 50.0),
        "flow_m3h": (0.0, 1000.0),
        "motor_current_a": (0.0, 500.0),
        "power_kw": (0.0, 500.0),
        "vibration_mm_s": (0.0, 50.0),
        "bearing_temp_c": (0.0, 150.0),
        "seal_leak_ml_h": (0.0, 1000.0),
    },
    "ahu": {
        "ambient_temp_c": (-10.0, 60.0),
        "load_pct": (0.0, 120.0),
        "supply_air_temp_c": (0.0, 45.0),
        "return_air_temp_c": (0.0, 55.0),
        "airflow_m3h": (0.0, 100000.0),
        "filter_dp_pa": (0.0, 2500.0),
        "chw_valve_pct": (0.0, 100.0),
        "fan_power_kw": (0.0, 250.0),
        "vibration_mm_s": (0.0, 50.0),
        "bearing_temp_c": (0.0, 150.0),
    },
}

# Human-friendly labels and physical direction notes for explanations
SENSOR_LABELS: dict[str, str] = {
    "ambient_temp_c": "Ambient Temp (°C)",
    "load_pct": "Load (%)",
    "chw_supply_temp_c": "CHW Supply Temp (°C)",
    "chw_return_temp_c": "CHW Return Temp (°C)",
    "cw_in_temp_c": "CW In Temp (°C)",
    "cw_out_temp_c": "CW Out Temp (°C)",
    "cw_flow_m3h": "Condenser Water Flow (m³/h)",
    "evap_pressure_bar": "Evaporator Pressure (bar)",
    "cond_pressure_bar": "Condenser Pressure (bar)",
    "evap_approach_c": "Evaporator Approach (°C)",
    "cond_approach_c": "Condenser Approach (°C)",
    "superheat_c": "Superheat (°C)",
    "oil_temp_c": "Oil Temp (°C)",
    "vibration_mm_s": "Vibration (mm/s)",
    "power_kw": "Power Draw (kW)",
    "suction_pressure_bar": "Suction Pressure (bar)",
    "discharge_pressure_bar": "Discharge Pressure (bar)",
    "flow_m3h": "Flow Rate (m³/h)",
    "motor_current_a": "Motor Current (A)",
    "bearing_temp_c": "Bearing Temp (°C)",
    "seal_leak_ml_h": "Seal Leak (mL/h)",
    "supply_air_temp_c": "Supply Air Temp (°C)",
    "return_air_temp_c": "Return Air Temp (°C)",
    "airflow_m3h": "Airflow (m³/h)",
    "filter_dp_pa": "Filter Differential Pressure (Pa)",
    "chw_valve_pct": "CHW Valve Position (%)",
    "fan_power_kw": "Fan Power (kW)",
}


def score_to_health_band(score: float) -> str:
    """Map numeric health score (0-100) to Good / Watch / Critical."""
    if score >= 70.0:
        return "Good"
    if score >= 40.0:
        return "Watch"
    return "Critical"
