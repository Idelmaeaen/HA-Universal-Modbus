"""Tests for entity handling in the options flow."""

from __future__ import annotations

import asyncio
from inspect import unwrap
from pathlib import Path
import sys
import types
from unittest.mock import Mock

import pytest
import voluptuous as vol
from homeassistant.config_entries import ConfigEntryDisabler, ConfigEntryState

PACKAGE_PATH = Path(__file__).parents[1] / "custom_components" / "universal_modbus"
sys.modules.setdefault("custom_components", types.ModuleType("custom_components"))
package = sys.modules.setdefault(
    "custom_components.universal_modbus",
    types.ModuleType("custom_components.universal_modbus"),
)
package.__path__ = [str(PACKAGE_PATH)]

from custom_components.universal_modbus.config_flow import (  # noqa: E402
    FEEDBACK_TABLE_OPTIONS,
    TABLE_OPTIONS,
    UniversalModbusConfigFlow,
    UniversalModbusOptionsFlow,
)
from custom_components.universal_modbus import frontend  # noqa: E402
from custom_components.universal_modbus.frontend import HUB_SCHEMA  # noqa: E402


def _schema_keys(schema) -> set[str]:
    return {str(key.schema) for key in schema.schema}


def _flow() -> UniversalModbusOptionsFlow:
    flow = UniversalModbusOptionsFlow()
    flow._profile = lambda: {"defaults": {"byte_order": "big", "word_order": "big"}}
    return flow


def _entity_input(**overrides):
    values = {
        "name": "Status",
        "platform": "sensor",
        "table": "coil",
        "register": 0,
        "data_type": "bool",
        "options_json": '{"0": "Off", "1": "On"}',
        "device_class": "enum",
    }
    values.update(overrides)
    return values


def test_init_exposes_all_options_flow_steps() -> None:
    class TestOptionsFlow(UniversalModbusOptionsFlow):
        @property
        def config_entry(self):
            return types.SimpleNamespace(entry_id="test-entry")

        def async_show_menu(self, **kwargs):
            return kwargs

    flow = TestOptionsFlow()
    flow._profile = lambda: {
        "manufacturer": "Test",
        "model": "Device",
        "description": "Profile",
    }

    result = asyncio.run(flow.async_step_init())

    assert result["step_id"] == "init"
    assert result["menu_options"] == [
        "profile_info",
        "manage_entities",
        "import_profile",
        "export_profile",
    ]


def test_register_areas_use_modbus_read_function_names() -> None:
    expected = {
        "coil": "0x01 Read Coils",
        "discrete_input": "0x02 Read Discrete Inputs",
        "holding_register": "0x03 Read Holding Registers",
        "input_register": "0x04 Read Input Registers",
    }

    assert TABLE_OPTIONS == expected
    assert FEEDBACK_TABLE_OPTIONS == {"": "None", **expected}


def test_coil_sensor_schema_hides_options_and_enum_device_class() -> None:
    schema = UniversalModbusOptionsFlow._entity_details_schema(_entity_input())

    assert "options_json" not in _schema_keys(schema)
    device_class_validator = next(
        validator
        for key, validator in schema.schema.items()
        if key.schema == "device_class"
    )
    assert "enum" not in device_class_validator.container


def test_coil_sensor_discards_existing_options_and_enum_device_class() -> None:
    entity = _flow()._entity_from_input(
        _entity_input(options_json="not json"), "status"
    )

    assert entity.options == {}
    assert entity.device_class is None


def test_register_sensor_keeps_enum_options() -> None:
    values = _entity_input(table="holding_register", data_type="uint16")
    schema = UniversalModbusOptionsFlow._entity_details_schema(values)
    entity = _flow()._entity_from_input(values, "status")

    assert "options_json" in _schema_keys(schema)
    assert entity.options == {"0": "Off", "1": "On"}
    assert entity.device_class == "enum"


def test_string_sensor_options_save_and_reopen_register_count() -> None:
    flow = _flow()
    flow.async_show_form = lambda **kwargs: kwargs
    flow._entities = lambda: []
    flow._save = lambda entities: entities
    values = _entity_input(table="input_register", data_type="string")

    details = asyncio.run(flow.async_step_add_entity(values))["data_schema"]
    assert _schema_keys(details) == {"count", "icon"}
    assert details({})["count"] == 1
    with pytest.raises(vol.Invalid):
        details({"count": 126})

    saved, = asyncio.run(flow.async_step_add_entity_details(details({"count": 5})))
    assert saved["count"] == 5
    assert saved["options"] == {}
    assert saved["device_class"] is None
    flow._selected = lambda: saved
    edited = asyncio.run(flow.async_step_edit_entity(values))["data_schema"]
    assert edited({})["count"] == 5


@pytest.mark.parametrize("overrides", [{"table": "holding_register"}, {"platform": "number"}])
def test_string_sensor_reports_unsupported_selection_in_base_form(overrides) -> None:
    flow = _flow()
    flow.async_show_form = lambda **kwargs: kwargs
    values = {**_entity_input(table="input_register", data_type="string"), **overrides}

    result = asyncio.run(flow.async_step_add_entity(values))

    assert result["step_id"] == "add_entity"
    assert result["errors"] == {"data_type": "invalid_string_type"}


def test_select_and_binary_sensor_options_are_unchanged() -> None:
    select = _entity_input(
        platform="select",
        table="coil",
        options_json='{"Off": 0, "On": 1}',
        device_class="",
    )
    binary_sensor = _entity_input(platform="binary_sensor", device_class="")

    assert _flow()._entity_from_input(select, "mode").options == {"Off": 0, "On": 1}
    assert _flow()._entity_from_input(binary_sensor, "status").options == {
        "0": "Off",
        "1": "On",
    }


def test_advanced_formula_fields_follow_checkbox_and_entity_type() -> None:
    sensor = _entity_input(
        table="holding_register",
        data_type="uint16",
        advanced_calculation=True,
    )
    number = {**sensor, "platform": "number", "device_class": ""}

    sensor_keys = _schema_keys(
        UniversalModbusOptionsFlow._entity_details_schema(sensor)
    )
    number_keys = _schema_keys(
        UniversalModbusOptionsFlow._entity_details_schema(number)
    )

    assert "read_formula" in sensor_keys
    assert "write_formula" not in sensor_keys
    assert {"read_formula", "write_formula"} <= number_keys
    sensor["advanced_calculation"] = False
    assert "read_formula" not in _schema_keys(
        UniversalModbusOptionsFlow._entity_details_schema(sensor)
    )


def test_entity_input_keeps_advanced_formulas() -> None:
    values = _entity_input(
        table="holding_register", data_type="uint16", advanced_calculation=True,
        read_formula="register_value / 10",
    )

    assert _flow()._entity_from_input(values, "status").read_formula == "register_value / 10"


def test_write_mode_schema_uses_modbus_function_names() -> None:
    coil_schema = UniversalModbusOptionsFlow._entity_details_schema(
        _entity_input(platform="switch", device_class="")
    )
    register_schema = UniversalModbusOptionsFlow._entity_details_schema(
        _entity_input(
            platform="number",
            table="holding_register",
            data_type="uint16",
            device_class="",
        )
    )

    coil_modes = next(
        validator.container
        for key, validator in coil_schema.schema.items()
        if key.schema == "write_mode"
    )
    register_modes = next(
        validator.container
        for key, validator in register_schema.schema.items()
        if key.schema == "write_mode"
    )

    assert coil_modes == {
        "auto": "Auto",
        "single": "0x05 Write Single Coil",
        "multiple": "0x0F Write Multiple Coils",
    }
    assert register_modes == {
        "auto": "Auto",
        "single": "0x06 Write Single Register",
        "multiple": "0x10 Write Multiple Registers",
    }


def test_multi_register_data_type_hides_single_write_mode() -> None:
    schema = UniversalModbusOptionsFlow._entity_details_schema(
        _entity_input(
            platform="number",
            table="holding_register",
            data_type="float32",
            device_class="",
        )
    )
    write_modes = next(
        validator.container
        for key, validator in schema.schema.items()
        if key.schema == "write_mode"
    )

    assert write_modes == {
        "auto": "Auto",
        "multiple": "0x10 Write Multiple Registers",
    }


def test_entity_input_keeps_write_mode() -> None:
    values = _entity_input(
        platform="number",
        table="holding_register",
        data_type="uint16",
        device_class="",
        write_mode="multiple",
    )

    assert _flow()._entity_from_input(values, "setpoint").write_mode == "multiple"


def test_hub_unit_id_255_is_accepted_in_both_setup_paths() -> None:
    flow = UniversalModbusConfigFlow()
    flow.async_show_form = lambda **kwargs: kwargs
    schema = asyncio.run(flow.async_step_user())["data_schema"]
    hub = {"name": "Boiler", "host": "192.0.2.1", "slave": 255}

    for validate in (schema, HUB_SCHEMA):
        assert validate(hub)["slave"] == 255
        with pytest.raises(vol.Invalid):
            validate({**hub, "slave": 256})


def test_hub_request_delay_defaults_to_zero_in_both_setup_paths() -> None:
    flow = UniversalModbusConfigFlow()
    flow.async_show_form = lambda **kwargs: kwargs
    schema = asyncio.run(flow.async_step_user())["data_schema"]
    hub = {"name": "Boiler", "host": "192.0.2.1"}

    for validate in (schema, HUB_SCHEMA):
        assert validate(hub)["request_delay_ms"] == 0
        assert validate({**hub, "request_delay_ms": 2100})["request_delay_ms"] == 2100
        for invalid_delay in (-1, 2.1):
            with pytest.raises(vol.Invalid):
                validate({**hub, "request_delay_ms": invalid_delay})


def test_disabled_hub_keeps_profile_in_editor_and_rejects_writes(monkeypatch) -> None:
    coordinator = types.SimpleNamespace(
        data={"status": True}, last_error="Stale connection error",
    )
    definition = _flow()._entity_from_input(_entity_input(), "status").to_dict()
    paused = types.SimpleNamespace(
        domain=frontend.DOMAIN, entry_id="paused", title="Paused",
        disabled_by=ConfigEntryDisabler.USER, state=ConfigEntryState.NOT_LOADED,
        data={"host": "192.0.2.1"}, options={"entities": [definition]},
        runtime_data=coordinator,
    )
    active = types.SimpleNamespace(**{
        **vars(paused), "entry_id": "active", "title": "Active", "disabled_by": None,
        "state": ConfigEntryState.LOADED,
    })
    hass = types.SimpleNamespace(config_entries=types.SimpleNamespace(
        async_entries=lambda domain: [paused, active],
        async_get_entry=lambda entry_id: paused,
    ))
    connection = Mock()
    monkeypatch.setattr(frontend.dr, "async_get", lambda _hass: Mock(
        async_get_device=Mock(return_value=None),
    ))
    monkeypatch.setattr(frontend.er, "async_get", lambda _hass: Mock())
    monkeypatch.setattr(frontend.er, "async_entries_for_config_entry", lambda *_args: [])

    unwrap(frontend.websocket_get_editor_data)(hass, connection, {"id": 1})
    disabled_hub, active_hub = connection.send_result.call_args.args[1]["entries"]
    assert disabled_hub["disabled"] is True
    assert disabled_hub["hub"] == paused.data
    assert disabled_hub["profile"]["entities"][0]["key"] == "status"
    assert disabled_hub["values"] == {}
    assert disabled_hub["error"] is None
    assert active_hub["disabled"] is False
    assert active_hub["values"] == {"status": True}

    asyncio.run(unwrap(frontend.websocket_write_value)(
        hass, connection, {"id": 2, "entry_id": "paused", "key": "status"},
    ))
    assert connection.send_error.call_args.args[:2] == (2, "hub_disabled")


def test_entity_polling_overrides_round_trip_and_can_be_cleared() -> None:
    values = _entity_input(unit_id=0, scan_interval=60)
    flow = _flow()
    entity = flow._entity_from_input(values, "status")
    assert entity.to_dict()["unit_id"] == 0
    assert entity.to_dict()["scan_interval"] == 60

    schema = flow._entity_base_schema(entity.to_dict())
    suggested = {field.schema: field.description for field in schema.schema}
    assert suggested["unit_id"] == {"suggested_value": 0}
    assert suggested["scan_interval"] == {"suggested_value": 60}

    flow._selected = entity.to_dict

    async def edit_details():
        return flow._entity_from_input(flow._entity_draft, entity.key)

    flow.async_step_edit_entity_details = edit_details
    edited = asyncio.run(flow.async_step_edit_entity({"name": "New name", "platform": "sensor"}))
    assert (edited.name, edited.key) == ("New name", "status")
    assert edited.unit_id is None
    assert edited.scan_interval is None


@pytest.mark.parametrize(("field", "value"), [("unit_id", 256), ("scan_interval", 0)])
def test_invalid_polling_overrides_are_rejected(field, value) -> None:
    with pytest.raises(ValueError):
        _flow()._entity_from_input(_entity_input(**{field: value}), "status")
