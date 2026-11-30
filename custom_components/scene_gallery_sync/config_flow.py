"""The config flow: one setting, the folder under www/ the tile looks in."""

from __future__ import annotations

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback

from .const import DEFAULT_FOLDER, DOMAIN, FOLDER_OK


class SceneGallerySyncFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """One instance is all it takes."""

    VERSION = 1

    async def async_step_user(self, user_input: dict | None = None):
        if self._async_current_entries():
            return self.async_abort(reason="single_instance")
        errors: dict[str, str] = {}
        if user_input is not None:
            folder = str(user_input.get("folder") or "").strip()
            if FOLDER_OK.match(folder):
                return self.async_create_entry(title="Scene Gallery Sync", data={"folder": folder})
            errors["folder"] = "invalid_folder"
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required("folder", default=DEFAULT_FOLDER): str}),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return SceneGallerySyncOptions(config_entry)


class SceneGallerySyncOptions(config_entries.OptionsFlow):
    """The folder can change; the tile's option says the same one."""

    def __init__(self, config_entry) -> None:
        self._entry = config_entry

    async def async_step_init(self, user_input: dict | None = None):
        errors: dict[str, str] = {}
        if user_input is not None:
            folder = str(user_input.get("folder") or "").strip()
            if FOLDER_OK.match(folder):
                self.hass.config_entries.async_update_entry(self._entry, data={"folder": folder})
                return self.async_create_entry(title="", data={})
            errors["folder"] = "invalid_folder"
        current = (
            self._entry.options.get("folder")
            or self._entry.data.get("folder")
            or DEFAULT_FOLDER
        )
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({vol.Required("folder", default=current): str}),
            errors=errors,
        )
