"""Universal Modbus integration."""
from __future__ import annotations

import json
from pathlib import Path

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.typing import ConfigType

from .const import (
    CONF_ENTITIES,
    DOMAIN,
    PLATFORMS,
    PROFILE_DIRECTORY,
    SERVICE_EXPORT_PROFILE,
)
from .coordinator import UniversalModbusCoordinator
from .frontend import async_setup_frontend

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register integration-wide services."""

    async def export_profile(call: ServiceCall) -> None:
        entry_id = call.data["entry_id"]
        filename = call.data.get("filename", f"{entry_id}.json")
        if not filename.endswith(".json") or Path(filename).name != filename:
            raise ValueError("filename must be a plain .json filename")
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.domain != DOMAIN:
            raise ValueError("Unknown Universal Modbus config entry")
        profile = entry.options.get(
            "profile",
            {"schema_version": 1, "name": entry.title, "entities": []},
        )
        directory = Path(hass.config.path(PROFILE_DIRECTORY))
        await hass.async_add_executor_job(directory.mkdir, parents=True, exist_ok=True)
        target = directory / filename
        payload = json.dumps(profile, indent=2, ensure_ascii=False)
        await hass.async_add_executor_job(target.write_text, payload, "utf-8")

    hass.services.async_register(DOMAIN, SERVICE_EXPORT_PROFILE, export_profile)
    await async_setup_frontend(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up one Modbus device."""
    coordinator = UniversalModbusCoordinator(hass, entry)
    try:
        await coordinator.async_config_entry_first_refresh()
        entry.runtime_data = coordinator
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except Exception:
        await coordinator.async_shutdown()
        raise
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload one Modbus device."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_shutdown()
    return unloaded


async def _async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
    # A disabled or unavailable entity may not have been added by the reload.
    registry = er.async_get(hass)
    for definition in entry.options.get(CONF_ENTITIES, []):
        platform = definition["platform"]
        if platform == "toggle_switch":
            platform = "switch"
        entity_id = registry.async_get_entity_id(
            platform, DOMAIN, f"{entry.entry_id}_{definition['key']}"
        )
        registered = registry.async_get(entity_id) if entity_id is not None else None
        if registered is not None and registered.original_name != definition["name"]:
            registry.async_update_entity(
                registered.entity_id, original_name=definition["name"]
            )
