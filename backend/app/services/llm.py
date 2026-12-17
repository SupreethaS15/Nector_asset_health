"""Watch vs. Critical maintenance recommendations using Groq (free tier) with fallback."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from backend.app.core.config import get_settings

logger = logging.getLogger(__name__)

# Watch band: non-invasive monitoring & environmental/load verification (no repair yet)
WATCH_ADVISORIES: dict[str, str] = {
    "condenser_fouling": "Monitor condenser approach and pressure trend; verify cooling tower load and ambient heat rejection.",
    "low_condenser_flow": "Watch condenser water flow and delta-T; verify pump staging and bypass valve position.",
    "refrigerant_leak": "Monitor evaporator superheat and suction pressure drift under steady building load.",
    "seal_leak": "Watch seal drip rate and discharge pressure; check whether system pressure spikes are causing seepage.",
    "bearing_wear": "Monitor bearing temperature and vibration trend; verify pump duty cycle and load conditions.",
    "cavitation": "Watch suction pressure and flow stability; check for transient demand surges before intervening.",
    "fan_bearing_wear": "Monitor supply fan vibration and bearing temperature; verify VFD speed and duct static pressure.",
    "clogged_filter": "Watch filter differential pressure and airflow; confirm whether peak occupancy load is driving the rise.",
    "cooling_coil_fouling": "Monitor supply air temperature and CHW valve opening; check chilled-water supply setpoint.",
}

# Critical band: confirmed degradation requiring direct physical repair
CRITICAL_REPAIRS: dict[str, str] = {
    "condenser_fouling": "Action required: Brush/descale condenser tubes and service cooling tower water treatment.",
    "low_condenser_flow": "Action required: Clear condenser water strainer, open isolation valves, and verify flow switch.",
    "refrigerant_leak": "Action required: Leak-test joints and shaft seals, repair leak, and recharge refrigerant.",
    "seal_leak": "Action required: Shut down pump, replace mechanical shaft seal, and verify shaft alignment.",
    "bearing_wear": "Action required: Replace worn pump bearings, lubricate housing, and laser-align shaft.",
    "cavitation": "Action required: Clear suction strainer/line, restore NPSHa, and inspect impeller for pitting.",
    "fan_bearing_wear": "Action required: Replace AHU fan bearings and inspect belt tension and sheave alignment.",
    "clogged_filter": "Action required: Replace clogged AHU pre-filters and bag filters to restore airflow.",
    "cooling_coil_fouling": "Action required: Clean cooling coil fins, flush coil tubes, and calibrate CHW valve.",
}


def generate_recommendation(
    asset_id: str,
    asset_type: str,
    health_score: float,
    health_band: str,
    rul_hours: int,
    predicted_fault: str,
    explanation: list[dict[str, Any]],
    recent_history: list[dict[str, str]] | None = None,
    allow_remote_llm: bool = True,
) -> tuple[str, str]:
    """Return a band-appropriate 1-sentence recommendation and source ('groq' | 'fallback')."""
    if health_band == "Good" and predicted_fault == "none":
        return "Operating normally. Continue routine monitoring.", "fallback"

    settings = get_settings()
    if allow_remote_llm and settings.GROQ_API_KEY.strip():
        try:
            text = _call_groq(
                api_key=settings.GROQ_API_KEY.strip(),
                model=settings.GROQ_MODEL,
                base_url=settings.LLM_BASE_URL.rstrip("/"),
                asset_id=asset_id,
                asset_type=asset_type,
                health_score=health_score,
                health_band=health_band,
                rul_hours=rul_hours,
                predicted_fault=predicted_fault,
                explanation=explanation,
                recent_history=recent_history or [],
            )
            if text:
                return text, "groq"
        except Exception as exc:
            logger.warning("Groq recommendation failed for %s, using fallback: %s", asset_id, exc)

    return _fallback_recommendation(
        asset_type=asset_type,
        health_band=health_band,
        predicted_fault=predicted_fault,
    ), "fallback"


def _call_groq(
    *,
    api_key: str,
    model: str,
    base_url: str,
    asset_id: str,
    asset_type: str,
    health_score: float,
    health_band: str,
    rul_hours: int,
    predicted_fault: str,
    explanation: list[dict[str, Any]],
    recent_history: list[dict[str, str]],
) -> str:
    drivers = "; ".join(item.get("summary", "") for item in explanation[:2]) or "N/A"
    history_lines = "; ".join(f"{h['date']}: {h['action']}" for h in recent_history[:2]) or "None"

    if health_band == "Watch":
        guidance = (
            "Status is WATCH (early warning, not yet critical). Give ONE short sentence (max 20 words) "
            "explaining what trend/operating condition to monitor or verify; do NOT tell them to disassemble or replace parts yet."
        )
    else:
        guidance = (
            "Status is CONFIRMED CRITICAL. Give ONE short sentence (max 20 words) starting with 'Action required:' "
            "stating the exact physical repair to perform."
        )

    prompt = (
        f"Asset: {asset_id} ({asset_type}) | Health: {health_score:.0f}/100 ({health_band}) | RUL: {rul_hours}h\n"
        f"Fault: {predicted_fault} | Drivers: {drivers} | Recent work: {history_lines}\n"
        f"{guidance}"
    )
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": "Give one concise sentence tailored to Watch (monitor) vs Critical (repair). No preamble."},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.2,
        "max_tokens": 65,
    }
    with httpx.Client(timeout=8.0) as client:
        resp = client.post(
            f"{base_url}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=payload,
        )
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"].strip()


def _fallback_recommendation(
    *,
    asset_type: str,
    health_band: str,
    predicted_fault: str,
) -> str:
    if health_band == "Watch":
        return WATCH_ADVISORIES.get(
            predicted_fault,
            f"Monitor {asset_type} sensor drift and operating load conditions before scheduling repair.",
        )
    return CRITICAL_REPAIRS.get(
        predicted_fault,
        f"Action required: Inspect and service {asset_type} mechanical and electrical components.",
    )
