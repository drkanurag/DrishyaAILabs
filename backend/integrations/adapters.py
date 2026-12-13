"""Pluggable ingestion adapters (Simulation, CSV, OPC UA, MQTT)."""

from __future__ import annotations

import random
import uuid
from datetime import datetime, timezone
from typing import Any, Protocol

from backend.schemas.alarm import AlarmEventInput


class IngestionAdapter(Protocol):
    name: str
    connected: bool
    mode: str

    def status(self) -> dict[str, Any]: ...


class SimulationAdapter:
    """Synthetic replay and burst simulator for demonstration and testing."""

    name = "simulation_replay"
    connected = True
    mode = "SIMULATION"

    _TEMPLATES = [
        (
            "PI-204A",
            "P-204",
            "CONSOLE-EVAP",
            "Pressure",
            "HIGH",
            "Pump P-204 discharge pressure high (simulated)",
        ),
        (
            "TI-303",
            "HX-03",
            "CONSOLE-EVAP",
            "Temperature",
            "MEDIUM",
            "Heat Exchanger HX-03 outlet temperature high (simulated)",
        ),
        (
            "FIC-207",
            "V-110",
            "CONSOLE-SEP",
            "Flow",
            "LOW",
            "Control Valve V-110 flow deviation (simulated)",
        ),
        (
            "LI-301",
            "T-301",
            "CONSOLE-SEP",
            "Level",
            "MEDIUM",
            "Surge Tank T-301 level high (simulated)",
        ),
        (
            "PI-102",
            "B-102",
            "CONSOLE-UTIL",
            "Pressure",
            "HIGH",
            "Boiler B-102 steam header pressure high (simulated)",
        ),
    ]

    def generate_event(
        self,
        site_id: str,
        tag_override: str | None = None,
        state: str = "ACTIVE",
    ) -> AlarmEventInput:
        chosen = next(
            (t for t in self._TEMPLATES if t[0] == tag_override),
            random.choice(self._TEMPLATES),
        )
        tag, asset, console, atype, prio, msg = chosen
        return AlarmEventInput(
            source_event_id=f"sim-{uuid.uuid4().hex[:12]}",
            site_id=site_id,
            asset_id=asset,
            console_id=console,
            tag_name=tag,
            alarm_type=atype,
            state=state if state in {"ACTIVE", "CLEARED", "ACKNOWLEDGED"} else "ACTIVE",
            priority=prio,
            message=msg,
            occurred_at=datetime.now(timezone.utc),
            raw_payload={"simulated": True, "generator": "SimulationAdapter"},
        )

    def status(self) -> dict[str, Any]:
        return {
            "adapter": self.name,
            "connected": self.connected,
            "mode": self.mode,
            "note": "Generating synthetic events; not connected to a live DCS/PLC.",
        }


class OPCUAAdapter:
    """Read-only OPC UA adapter interface (requires explicit OT network authorization)."""

    name = "opcua_readonly"
    connected = False
    mode = "DISCONNECTED"

    def status(self) -> dict[str, Any]:
        return {
            "adapter": self.name,
            "connected": False,
            "mode": self.mode,
            "note": "OPC UA endpoint not configured. Requires authorized read-only OT DMZ bridge.",
        }


class MQTTAdapter:
    """Read-only MQTT sparkplug/alarm broker adapter interface."""

    name = "mqtt_readonly"
    connected = False
    mode = "DISCONNECTED"

    def status(self) -> dict[str, Any]:
        return {
            "adapter": self.name,
            "connected": False,
            "mode": self.mode,
            "note": "MQTT broker not configured. Use simulation or REST/CSV ingestion.",
        }
