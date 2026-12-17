"""Data models and validation for Universal Modbus profiles."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, NotRequired, TypedDict

from .const import (
    CONF_BATCH_READS,
    DEFAULT_BATCH_READS,
    MAX_REGISTER_READ,
    MAX_UNIT_ID,
    PROFILE_SCHEMA_VERSION,
)
from .formula import (
    DEFAULT_READ_FORMULA,
    DEFAULT_WRITE_FORMULA,
    validate_formula,
)

SUPPORTED_PLATFORMS = {"sensor", "binary_sensor", "switch", "toggle_switch", "button", "number", "select"}
SUPPORTED_TABLES = {"coil", "discrete_input", "holding_register", "input_register"}
SUPPORTED_DATA_TYPES = {"bool", "int16", "uint16", "int32", "uint32", "int64", "uint64", "float32", "string"}
SUPPORTED_ORDERS = {"big", "little"}
SUPPORTED_WRITE_MODES = {"auto", "single", "multiple"}


def automatic_count_for_data_type(data_type: str) -> int:
    """Return the fixed bit/register width for a supported data type."""
    if data_type in {"int64", "uint64"}:
        return 4
    return 2 if data_type in {"int32", "uint32", "float32"} else 1


def supports_string(platform: str, table: str) -> bool:
    """Return whether the entity can expose text from Modbus registers."""
    return platform == "sensor" and table in {"holding_register", "input_register"}


def _option_code_order(value: int | float | str) -> Decimal:
    """Order numeric codes and keep nonnumeric entries in their original order."""
    try:
        code = Decimal(str(value))
    except InvalidOperation:
        return Decimal("Infinity")
    return code if code.is_finite() else Decimal("Infinity")


class SelectOption(TypedDict):
    read: list[int]
    write: NotRequired[int]


def _select_option_order(option: int | float | str | SelectOption) -> Decimal:
    return _option_code_order(min(option["read"]) if isinstance(option, dict) else option)


@dataclass(slots=True)
class ModbusEntityDefinition:
    """One Modbus-backed Home Assistant entity."""

    key: str
    name: str
    platform: str
    table: str
    register: int
    data_type: str = "int16"
    count: int = 1
    scale: float = 1.0
    offset: float = 0.0
    advanced_calculation: bool = False
    read_formula: str = DEFAULT_READ_FORMULA
    write_formula: str = DEFAULT_WRITE_FORMULA
    unit: str | None = None
    icon: str | None = None
    device_class: str | None = None
    state_class: str | None = None
    display_precision: int | None = None
    byte_order: str = "big"
    word_order: str = "big"
    writable: bool = False
    write_mode: str = "auto"
    feedback_table: str | None = None
    feedback_register: int | None = None
    command_on: int | bool = True
    command_off: int | bool = False
    pulse_ms: int | None = None
    minimum: float = 0.0
    maximum: float = 100.0
    step: float = 1.0
    options: dict[str, int | float | str | SelectOption] | list[str] = field(default_factory=dict)
    unit_id: int | None = None
    scan_interval: int | None = None
    write_confirmation: bool = True

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "ModbusEntityDefinition":
        normalized = dict(value)
        if "register" not in normalized and "address" in normalized:
            normalized["register"] = normalized.pop("address")
        else:
            normalized.pop("address", None)
        if "feedback_register" not in normalized and "feedback_address" in normalized:
            normalized["feedback_register"] = normalized.pop("feedback_address")
        else:
            normalized.pop("feedback_address", None)
        entity = cls(**normalized)
        if entity.platform not in SUPPORTED_PLATFORMS:
            raise ValueError(f"Unsupported platform: {entity.platform}")
        if entity.table not in SUPPORTED_TABLES:
            raise ValueError(f"Unsupported table: {entity.table}")
        if entity.data_type not in SUPPORTED_DATA_TYPES:
            raise ValueError(f"Unsupported data type: {entity.data_type}")
        if entity.table in {"coil", "discrete_input"} and entity.data_type != "bool":
            raise ValueError(f"Table {entity.table} only supports bool data")
        if entity.byte_order not in SUPPORTED_ORDERS or entity.word_order not in SUPPORTED_ORDERS:
            raise ValueError("Unsupported byte or word order")
        if entity.write_mode not in SUPPORTED_WRITE_MODES:
            raise ValueError(f"Unsupported write mode: {entity.write_mode}")
        if entity.register < 0:
            raise ValueError("Register is invalid")
        if entity.unit_id is not None and (
            type(entity.unit_id) is not int or not 0 <= entity.unit_id <= MAX_UNIT_ID
        ):
            raise ValueError(f"Unit ID must be an integer from 0 to {MAX_UNIT_ID}")
        if entity.scan_interval is not None and (
            type(entity.scan_interval) is not int or entity.scan_interval < 1
        ):
            raise ValueError("Scan interval must be a positive integer")
        if not isinstance(entity.write_confirmation, bool):
            raise ValueError("Write confirmation must be a boolean")
        if entity.data_type == "string":
            if not supports_string(entity.platform, entity.table):
                raise ValueError("String data requires a sensor on holding or input registers")
            if type(entity.count) is not int or not 1 <= entity.count <= MAX_REGISTER_READ:
                raise ValueError(f"String register count must be between 1 and {MAX_REGISTER_READ}")
            if entity.register + entity.count > 0x10000:
                raise ValueError("String extends beyond the Modbus register address range")
            if (
                entity.writable
                or entity.write_mode != "auto"
                or entity.feedback_table
                or entity.feedback_register is not None
            ):
                raise ValueError("String sensors require direct, read-only register access")
            if (
                entity.unit or entity.device_class or entity.state_class or entity.options
                or entity.display_precision is not None or entity.advanced_calculation
            ):
                raise ValueError("String sensors only support plain text values")
        else:
            entity.count = automatic_count_for_data_type(entity.data_type)
        if entity.advanced_calculation:
            validate_formula(entity.read_formula, "register_value")
            if entity.writable:
                validate_formula(entity.write_formula, "value")
        if (
            entity.write_mode == "single"
            and entity.table == "holding_register"
            and entity.count > 1
        ):
            raise ValueError("Write Single Register only supports one-register data types")
        if entity.write_mode != "auto" and entity.table not in {
            "coil",
            "holding_register",
        }:
            raise ValueError("Explicit write modes require a writable register area")
        if entity.display_precision is not None and not 0 <= entity.display_precision <= 6:
            raise ValueError("Display precision must be between 0 and 6")
        if entity.feedback_table and entity.feedback_table not in SUPPORTED_TABLES:
            raise ValueError("Unsupported feedback table")
        if entity.platform == "toggle_switch" and not entity.pulse_ms:
            raise ValueError("Toggle switches require a positive pulse duration")
        if entity.platform == "select":
            entity._validate_select_options()
        if entity.options and entity.platform in {"sensor", "binary_sensor"} and not isinstance(entity.options, (dict, list)):
            raise ValueError("Sensor options must be an object or list")
        if entity.options and entity.platform == "sensor":
            if entity.device_class != "enum":
                raise ValueError("Sensor options require enum device class")
            if entity.state_class or entity.unit:
                raise ValueError("Sensor options cannot be combined with state class or unit")
        if entity.platform == "sensor" and isinstance(entity.options, dict):
            entity.options = dict(
                sorted(entity.options.items(), key=lambda item: _option_code_order(item[0]))
            )
        return entity

    def _validate_select_options(self) -> None:
        if not self.options:
            raise ValueError("Select entities require options")
        if not isinstance(self.options, dict):
            raise ValueError("Select options must be an object")

        # Existing scalar-only mappings can have multiple labels for one code.
        seen_codes: set[int | float | str] = set()
        for label, option in self.options.items():
            if isinstance(option, dict):
                continue
            if not isinstance(option, (int, float, str)):
                raise ValueError(f"Select option {label!r} must be a code or an object")
            seen_codes.add(option)

        for label, option in self.options.items():
            if not isinstance(option, dict):
                continue
            if option.keys() - {"read", "write"}:
                raise ValueError(f"Unknown select option fields for {label!r}")
            codes = option.get("read")
            if (
                not isinstance(codes, list) or not codes
                or any(type(code) is not int for code in codes)
            ):
                raise ValueError(f"Select option {label!r} requires a nonempty list of integer read codes")
            if (self.writable or "write" in option) and type(option.get("write")) is not int:
                raise ValueError(f"Select option {label!r} requires an integer write code")
            unique_codes = set(codes)
            if len(unique_codes) != len(codes) or not seen_codes.isdisjoint(unique_codes):
                raise ValueError(f"Select read codes must be unique across options (conflict in {label!r})")
            seen_codes.update(unique_codes)

        self.options = dict(sorted(self.options.items(), key=lambda item: _select_option_order(item[1])))

    def select_option_for_value(self, value: int | float | str | None) -> str | None:
        """Return the label for a decoded Modbus value."""
        for label, option in self.options.items():
            read_codes = option["read"] if isinstance(option, dict) else (option,)
            if value in read_codes:
                return label
        return None

    def select_write_code(self, label: str) -> int | float | str:
        """Return the configured value to write for a select label."""
        option = self.options[label]
        return option["write"] if isinstance(option, dict) else option

    def to_dict(self) -> dict[str, Any]:
        """Serialize the entity definition for config entry options."""
        return asdict(self)


@dataclass(slots=True)
class ModbusProfile:
    """Portable profile containing a complete device definition."""

    name: str
    manufacturer: str = ""
    model: str = ""
    description: str = ""
    schema_version: int = PROFILE_SCHEMA_VERSION
    defaults: dict[str, Any] = field(default_factory=dict)
    entities: list[ModbusEntityDefinition] = field(default_factory=list)
    batch_reads: bool = DEFAULT_BATCH_READS

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "ModbusProfile":
        version = int(value.get("schema_version", 0))
        if version != PROFILE_SCHEMA_VERSION:
            raise ValueError(f"Unsupported profile schema version: {version}")
        batch_reads = value.get(CONF_BATCH_READS, DEFAULT_BATCH_READS)
        if type(batch_reads) is not bool:
            raise ValueError("Batch reads must be a boolean")
        entities = [ModbusEntityDefinition.from_dict(item) for item in value.get("entities", [])]
        defaults = dict(value.get("defaults", {}))
        for order in ("byte_order", "word_order"):
            if order in defaults and defaults[order] not in SUPPORTED_ORDERS:
                raise ValueError(f"Unsupported profile default: {order}")
        keys = [entity.key for entity in entities]
        if len(keys) != len(set(keys)):
            raise ValueError("Entity keys must be unique")
        return cls(
            name=str(value["name"]),
            manufacturer=str(value.get("manufacturer", "")),
            model=str(value.get("model", "")),
            description=str(value.get("description", "")),
            schema_version=version,
            defaults=defaults,
            entities=entities,
            batch_reads=batch_reads,
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
