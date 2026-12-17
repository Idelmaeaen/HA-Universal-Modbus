"""Regression tests for Modbus value mappings in Home Assistant."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock

import pytest

PACKAGE_PATH = Path(__file__).parents[1] / "custom_components" / "universal_modbus"
sys.modules.setdefault("custom_components", ModuleType("custom_components"))
package = sys.modules.setdefault(
    "custom_components.universal_modbus", ModuleType("custom_components.universal_modbus")
)
package.__path__ = [str(PACKAGE_PATH)]

from custom_components.universal_modbus.models import ModbusEntityDefinition  # noqa: E402
from custom_components.universal_modbus.select import UniversalModbusSelect  # noqa: E402
from custom_components.universal_modbus.sensor import UniversalModbusSensor  # noqa: E402


def _coordinator(value):
    return SimpleNamespace(
        entry=SimpleNamespace(entry_id="test-entry", title="Test hub", options={}),
        data={"status": value},
        entity_errors={},
    )


@pytest.mark.parametrize(
    ("mapping", "expected"),
    [
        (
            {"10": "Alarm", "2": "Warning", "0": "OK", "-1": "Disabled"},
            ["Disabled", "OK", "Warning", "Alarm"],
        ),
        (["OK", "Alarm"], ["OK", "Alarm"]),
    ],
)
def test_enum_sensor_accepts_an_unmapped_code(mapping, expected) -> None:
    definition = ModbusEntityDefinition.from_dict(
        {
            "key": "status",
            "name": "Status",
            "platform": "sensor",
            "table": "input_register",
            "register": 0,
            "device_class": "enum",
            "options": mapping,
        }
    )
    coordinator = _coordinator("OK" if isinstance(mapping, list) else 0)
    sensor = UniversalModbusSensor(coordinator, definition)
    assert sensor.state == "OK"
    assert sensor.options == expected

    coordinator.data["status"] = 6
    assert sensor.state == "6"
    assert sensor.options == [*expected, "6"]

    coordinator.data["status"] = None
    assert sensor.state is None
    assert sensor.options == expected

    coordinator.data["status"] = "Alarm" if isinstance(mapping, list) else 10
    assert sensor.state == "Alarm"
    assert sensor.options == expected


def test_select_orders_labels_by_modbus_code() -> None:
    definition = ModbusEntityDefinition.from_dict(
        {
            "key": "status",
            "name": "Status",
            "platform": "select",
            "table": "holding_register",
            "register": 0,
            "options": {"Alarm": 10, "Warning": 2, "OK": 0, "Disabled": -1},
        }
    )
    select = UniversalModbusSelect(_coordinator(2), definition)
    assert select.options == ["Disabled", "OK", "Warning", "Alarm"]
    assert select.current_option == "Warning"


def test_select_reads_grouped_codes_and_writes_the_explicit_code() -> None:
    definition = ModbusEntityDefinition.from_dict(
        {
            "key": "status",
            "name": "Status",
            "platform": "select",
            "table": "holding_register",
            "register": 0,
            "writable": True,
            "options": {
                "Alarm": 70,
                "Charging": {"read": [68, 67], "write": 68},
                "Free": 65,
            },
        }
    )
    coordinator = _coordinator(67)
    coordinator.async_write_value = AsyncMock()
    select = UniversalModbusSelect(coordinator, definition)

    assert select.options == ["Free", "Charging", "Alarm"]
    for code in (67, 68):
        coordinator.data["status"] = code
        assert select.current_option == "Charging"
        assert select.extra_state_attributes == {"raw_value": code}
    coordinator.data["status"] = 71
    assert select.current_option is None

    asyncio.run(select.async_select_option("Charging"))
    coordinator.async_write_value.assert_awaited_once_with(definition, 68)
