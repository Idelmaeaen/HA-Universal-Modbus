"""Tests for fault-isolated Modbus polling."""

from __future__ import annotations

import asyncio
import sys
from threading import Lock
from types import MethodType, SimpleNamespace

import pytest
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

pymodbus = sys.modules.setdefault("pymodbus", SimpleNamespace())
pymodbus_client = sys.modules.setdefault("pymodbus.client", SimpleNamespace())
pymodbus_client.ModbusTcpClient = object

from custom_components.universal_modbus import coordinator as coordinator_module  # noqa: E402
from custom_components.universal_modbus.coordinator import (  # noqa: E402
    UniversalModbusCoordinator,
    _ReadBatch,
    _ReadItem,
)
from custom_components.universal_modbus.models import ModbusEntityDefinition  # noqa: E402


def _coil(key: str, name: str, register: int, **overrides) -> ModbusEntityDefinition:
    return ModbusEntityDefinition.from_dict(
        {
            "key": key,
            "name": name,
            "platform": "binary_sensor",
            "table": "coil",
            "register": register,
            "data_type": "bool",
            **overrides,
        }
    )


def test_invalid_address_does_not_block_valid_entity() -> None:
    valid = _coil("valid", "Valid coil", 5051)
    invalid = _coil("invalid", "Invalid coil", 5052)
    valid_item = _ReadItem(valid, "coil", 5051, 1)
    invalid_item = _ReadItem(invalid, "coil", 5052, 1)

    coordinator = UniversalModbusCoordinator.__new__(UniversalModbusCoordinator)
    coordinator.entities = [valid, invalid]
    coordinator._slave = 10
    batches = [_ReadBatch("coil", 5051, 2, (valid_item, invalid_item), 10)]
    coordinator._client_lock = Lock()
    coordinator._client = SimpleNamespace(close=lambda: None)
    coordinator.data = {}
    coordinator.entity_errors = {}
    coordinator.last_error = None
    coordinator.communication_error_count = 0
    coordinator.last_response_time_ms = None
    coordinator.last_successful_update = None
    coordinator._ensure_connected = MethodType(lambda self: None, coordinator)

    def read_batch(self, batch):
        assert batch.unit_id == 10
        if batch.count > 1 or batch.register == 5052:
            raise RuntimeError("IllegalAddress")
        return [1]

    coordinator._read_batch = MethodType(read_batch, coordinator)

    values = coordinator._read_all(batches)

    assert values == {"valid": True}
    assert coordinator.entity_errors == {"invalid": "IllegalAddress"}
    assert "Invalid coil (coil:5052): IllegalAddress" in coordinator.last_error
    assert coordinator.communication_error_count == 1
    assert coordinator.last_successful_update is not None


class _WriteResponse:
    def isError(self) -> bool:
        return False


class _WriteClient:
    def __init__(self) -> None:
        self.calls = []

    def close(self) -> None:
        pass

    def _record(self, method, *args, **kwargs):
        self.calls.append((method, args, kwargs))
        return _WriteResponse()

    def write_coil(self, *args, **kwargs):
        return self._record("write_coil", *args, **kwargs)

    def write_coils(self, *args, **kwargs):
        return self._record("write_coils", *args, **kwargs)

    def write_register(self, *args, **kwargs):
        return self._record("write_register", *args, **kwargs)

    def write_registers(self, *args, **kwargs):
        return self._record("write_registers", *args, **kwargs)

    def read_coils(self, address, *, count, device_id):
        self._record("read_coils", address, count, device_id)
        return SimpleNamespace(isError=lambda: False, bits=[False] * count)


def _write_coordinator() -> UniversalModbusCoordinator:
    coordinator = UniversalModbusCoordinator.__new__(UniversalModbusCoordinator)
    client = _WriteClient()
    shared = coordinator_module._SharedConnection(client)
    shared.references = 1
    coordinator._client = client
    coordinator._client_lock = shared.lock
    coordinator._connection_key = ("test", 502)
    coordinator._shared_connection = shared
    coordinator._slave = 10
    coordinator._device_id_parameter = "device_id"
    coordinator._request_delay = 0
    coordinator._ensure_connected = MethodType(lambda self: None, coordinator)
    return coordinator


def _polling_coordinator(entities, *, batch_reads=True):
    coordinator = _write_coordinator()
    coordinator._operation_lock = asyncio.Lock()
    coordinator._closing = False
    coordinator._active_pulses = set()
    coordinator.entities = entities
    coordinator.data = {}
    coordinator.entity_errors = {}
    coordinator.communication_error_count = 0
    coordinator.last_update_success = True
    coordinator._scan_interval = 5
    coordinator._poll_schedule = coordinator._build_poll_schedule(batch_reads)
    coordinator._next_poll = dict.fromkeys(
        (interval for interval, _ in coordinator._poll_schedule), 0
    )
    coordinator._force_refresh = False
    coordinator.updates = []
    coordinator.async_update_listeners = lambda: coordinator.updates.append(coordinator.data)

    async def run_job(job, *args):
        return job(*args)

    coordinator.hass = SimpleNamespace(
        loop=SimpleNamespace(time=lambda: 100.95), async_add_executor_job=run_job
    )
    return coordinator


@pytest.mark.parametrize(
    ("table", "data_type", "write_mode", "value", "method", "payload"),
    [
        ("coil", "bool", "auto", True, "write_coil", True),
        ("coil", "bool", "single", True, "write_coil", True),
        ("coil", "bool", "multiple", True, "write_coils", [True]),
        ("holding_register", "uint16", "auto", 7, "write_register", 7),
        ("holding_register", "uint16", "single", 7, "write_register", 7),
        ("holding_register", "uint16", "multiple", 7, "write_registers", [7]),
        ("holding_register", "uint32", "auto", 7, "write_registers", [0, 7]),
    ],
)
def test_write_mode_selects_modbus_function(
    table, data_type, write_mode, value, method, payload
) -> None:
    definition = ModbusEntityDefinition.from_dict(
        {
            "key": "command",
            "name": "Command",
            "platform": "switch" if table == "coil" else "number",
            "table": table,
            "register": 19,
            "data_type": data_type,
            "writable": True,
            "write_mode": write_mode,
        }
    )
    coordinator = _write_coordinator()

    coordinator._write_value(definition, value)

    assert coordinator._client.calls == [
        (method, (19, payload), {"device_id": 10})
    ]


def test_polling_batches_use_unit_ids_and_independent_intervals() -> None:
    coordinator = _polling_coordinator(
        [
            _coil("first", "First", 10),
            _coil("second", "Second", 11, unit_id=10, scan_interval=5),
            _coil("other_unit", "Other unit", 10, unit_id=0),
            _coil("fast", "Fast", 11, unit_id=255, scan_interval=2),
        ]
    )

    async def poll():
        coordinator.data = await coordinator._async_update_data()
        assert coordinator._client.calls == [
            ("read_coils", (10, 2, 10), {}),
            ("read_coils", (10, 1, 0), {}),
            ("read_coils", (11, 1, 255), {}),
        ]
        coordinator._client.calls.clear()
        coordinator.hass.loop.time = lambda: 102.05
        coordinator.entity_errors["other_unit"] = "Previous read failed"
        coordinator.data = await coordinator._async_update_data()
        assert coordinator._client.calls == [("read_coils", (11, 1, 255), {})]
        assert len(coordinator.data) == 4
        assert coordinator.entity_errors == {"other_unit": "Previous read failed"}
        assert coordinator.update_interval.total_seconds() == 2

    asyncio.run(poll())


def test_unbatched_polling_reads_due_entities_in_profile_order() -> None:
    coordinator = _polling_coordinator(
        [
            _coil("first", "First", 11, scan_interval=2),
            _coil("second", "Second", 50, unit_id=255),
            _coil("third", "Third", 10, scan_interval=2),
            _coil("fourth", "Fourth", 51, unit_id=255),
        ],
        batch_reads=False,
    )
    expected_calls = [
        ("read_coils", (11, 1, 10), {}),
        ("read_coils", (50, 1, 255), {}),
        ("read_coils", (10, 1, 10), {}),
        ("read_coils", (51, 1, 255), {}),
    ]

    async def poll():
        coordinator.data = await coordinator._async_update_data()
        assert coordinator._client.calls == expected_calls

        coordinator._client.calls.clear()
        coordinator.hass.loop.time = lambda: 102.05
        coordinator.data = await coordinator._async_update_data()
        assert coordinator._client.calls == [expected_calls[0], expected_calls[2]]
        assert len(coordinator.data) == 4
        assert coordinator._next_poll == {2: 104, 5: 105}

        coordinator._client.calls.clear()
        coordinator._force_refresh = True
        await coordinator._async_update_data()
        assert coordinator._client.calls == expected_calls

    asyncio.run(poll())


@pytest.mark.parametrize(
    ("byte_order", "word_order", "registers", "expected"),
    [("big", "big", [0x0041], "A"), ("little", "little", [0x00A4, 0xC357], "Wä")],
)
@pytest.mark.parametrize(
    ("table", "method"),
    [("holding_register", "read_holding_registers"), ("input_register", "read_input_registers")],
)
def test_register_poll_decodes_text_alongside_numeric_values(
    table, method, byte_order, word_order, registers, expected
) -> None:
    fields = {"platform": "sensor", "table": table}
    text = ModbusEntityDefinition.from_dict(
        dict(
            fields, key="text", name="Text", register=10, data_type="string",
            count=len(registers), byte_order=byte_order, word_order=word_order,
        )
    )
    number = ModbusEntityDefinition.from_dict(
        dict(fields, key="number", name="Number", register=10 + len(registers), data_type="uint16")
    )
    coordinator = _polling_coordinator([text, number])

    def read(address, *, count, device_id):
        coordinator._client._record(method, address, count, device_id)
        return SimpleNamespace(isError=lambda: False, registers=[*registers, 123])

    setattr(coordinator._client, method, read)

    assert asyncio.run(coordinator._async_update_data()) == {"text": expected, "number": 123}
    assert coordinator._client.calls == [(method, (10, len(registers) + 1, 10), {})]


def test_hub_pause_applies_to_polling_retries_writes_and_feedback(monkeypatch) -> None:
    command = _coil(
        "command", "Command", 19, platform="switch", writable=True,
        feedback_table="coil", feedback_register=10,
    )
    coordinator = _polling_coordinator([command, _coil("other", "Other", 11)])
    coordinator._request_delay = 2.1
    coordinator._next_request_at = 0.0
    current_time = 0.0
    request_times = []

    def advance(seconds):
        nonlocal current_time
        current_time += seconds

    read_coils = coordinator._client.read_coils

    def read(address, *, count, device_id):
        request_times.append(current_time)
        advance(0.25)
        if count > 1:
            raise RuntimeError("IllegalAddress")
        return read_coils(address, count=count, device_id=device_id)

    write_coil = coordinator._client.write_coil

    def write(*args, **kwargs):
        request_times.append(current_time)
        advance(0.25)
        return write_coil(*args, **kwargs)

    monkeypatch.setattr(coordinator_module, "perf_counter", lambda: current_time)
    monkeypatch.setattr(coordinator_module, "sleep", advance)
    monkeypatch.setattr(coordinator._client, "read_coils", read)
    monkeypatch.setattr(coordinator._client, "write_coil", write)

    async def poll_and_write():
        coordinator.data = await coordinator._async_update_data()
        advance(3)
        await coordinator.async_write_value(command, True)

    asyncio.run(poll_and_write())

    assert request_times == pytest.approx([0, 2.35, 4.7, 7.95, 10.3])
    assert coordinator.data == {"command": False, "other": False}


@pytest.mark.parametrize("confirmation", [True, False])
def test_write_publishes_feedback_or_ack_without_polling_other_entities(confirmation) -> None:
    command = _coil(
        "command", "Command", 19, platform="switch", writable=True, unit_id=255,
        feedback_table="coil", feedback_register=0, write_confirmation=confirmation,
    )
    coordinator = _polling_coordinator([command, _coil("other", "Other", 88)])
    coordinator.data = {"other": True}

    asyncio.run(coordinator.async_write_value(command, True))

    expected_calls = [("write_coil", (19, True), {"device_id": 255})]
    if confirmation:
        expected_calls.append(("read_coils", (0, 1, 255), {}))
    assert coordinator._client.calls == expected_calls
    assert coordinator.updates == [{"other": True, "command": not confirmation}]
    assert coordinator._next_poll == {5: 0}


def test_failed_feedback_preserves_last_value_and_reports_acknowledgement() -> None:
    command = _coil(
        "command", "Command", 19, platform="switch", writable=True,
        feedback_table="coil", feedback_register=0,
    )
    coordinator = _polling_coordinator([command])
    coordinator.data = {"command": False}

    def read_coils(*args, **kwargs):
        raise RuntimeError("Read timeout")

    coordinator._client.read_coils = read_coils
    with pytest.raises(UpdateFailed, match="write acknowledged.*feedback failed"):
        asyncio.run(coordinator.async_write_value(command, True))
    assert coordinator._client.calls == [
        ("write_coil", (19, True), {"device_id": 10}),
    ]
    assert coordinator.data == {"command": False}
    assert coordinator.entity_errors == {"command": "Read timeout"}


def test_pulse_reads_feedback_only_after_off_command() -> None:
    command = _coil(
        "command", "Command", 19, platform="toggle_switch", writable=True,
        pulse_ms=1, feedback_table="coil", feedback_register=0,
    )
    coordinator = _polling_coordinator([command])

    asyncio.run(coordinator.async_pulse(command))

    assert coordinator._client.calls == [
        ("write_coil", (19, True), {"device_id": 10}),
        ("write_coil", (19, False), {"device_id": 10}),
        ("read_coils", (0, 1, 10), {}),
    ]
    assert coordinator.updates == [{"command": False}]


def test_shutdown_waits_for_pulse_off_before_closing_client(monkeypatch) -> None:
    command = _coil(
        "command", "Command", 19, platform="toggle_switch", writable=True,
        pulse_ms=1000,
    )
    coordinator = _polling_coordinator([command])
    coordinator._client.close = lambda: coordinator._client.calls.append(("close",))

    async def verify_shutdown() -> None:
        pulse_waiting = asyncio.Event()
        finish_pulse = asyncio.Event()
        shutdown_started = asyncio.Event()

        async def hold_pulse(_delay):
            pulse_waiting.set()
            await finish_pulse.wait()

        async def stop_polling(_coordinator):
            shutdown_started.set()

        monkeypatch.setattr(coordinator_module, "asyncio", SimpleNamespace(
            get_running_loop=asyncio.get_running_loop,
            sleep=hold_pulse,
            wait=asyncio.wait,
        ))
        monkeypatch.setattr(DataUpdateCoordinator, "async_shutdown", stop_polling)

        pulse = asyncio.create_task(coordinator.async_pulse(command))
        await pulse_waiting.wait()
        shutdown = asyncio.create_task(coordinator.async_shutdown())
        await shutdown_started.wait()
        expected = [("write_coil", (19, True), {"device_id": 10})]
        assert coordinator._client.calls == expected
        with pytest.raises(UpdateFailed, match="shutting down"):
            await coordinator.async_write_value(command, True)

        finish_pulse.set()
        await asyncio.gather(pulse, shutdown)
        assert coordinator._client.calls == expected + [
            ("write_coil", (19, False), {"device_id": 10}),
            ("close",),
        ]

    asyncio.run(verify_shutdown())


def test_entries_on_same_endpoint_share_client_and_locks(monkeypatch) -> None:
    created = []

    class FakeClient:
        def __init__(self, **kwargs) -> None:
            self.options = kwargs
            self.closed = 0
            created.append(self)

        def read_holding_registers(self, *args, **kwargs) -> None:
            pass

        def close(self) -> None:
            self.closed += 1

    monkeypatch.setattr(coordinator_module, "ModbusTcpClient", FakeClient)
    monkeypatch.setattr(
        coordinator_module.DataUpdateCoordinator,
        "__init__",
        lambda *args, **kwargs: None,
    )

    def entry(port: int, slave: int) -> SimpleNamespace:
        return SimpleNamespace(
            data={
                "host": "192.0.2.10",
                "port": port,
                "slave": slave,
                "scan_interval": 5,
                "timeout": 3,
            },
            options={"profile": {"name": "Test", "entities": []}},
            entry_id=f"entry-{port}-{slave}",
        )

    first = UniversalModbusCoordinator(SimpleNamespace(), entry(502, 1))
    second = UniversalModbusCoordinator(SimpleNamespace(), entry(502, 2))
    other = UniversalModbusCoordinator(SimpleNamespace(), entry(503, 1))
    try:
        assert len(created) == 2
        assert first._client is second._client
        assert first._client is not other._client
        assert first._client_lock is second._client_lock
        assert first._operation_lock is second._operation_lock
        assert first._client_lock is not other._client_lock
        assert first._operation_lock is not other._operation_lock
        assert created[0].options == {
            "host": "192.0.2.10",
            "port": 502,
            "timeout": 3.0,
        }

        first._close_client()
        first._close_client()
        assert created[0].closed == 0
        second._close_client()
        second._close_client()
        assert created[0].closed == 1
        other._close_client()
        assert created[1].closed == 1
    finally:
        first._close_client()
        second._close_client()
        other._close_client()
