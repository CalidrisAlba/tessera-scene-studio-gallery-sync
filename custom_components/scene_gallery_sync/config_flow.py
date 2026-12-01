"""The config flow: the folder under www/ the tile looks in, and the lights-off keys."""

from __future__ import annotations

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback

from .const import DEFAULT_FOLDER, DEFAULT_OFF_NAME, DOMAIN, FOLDER_OK


def _form(user: bool, values: dict) -> vol.Schema:
    """The form of both flows: the folder, the off setting, the off entities' word."""
    return vol.Schema({
        vol.Required("folder", default=values.get("folder") or DEFAULT_FOLDER): str,
        vol.Required("off", default=bool(values.get("off"))): bool,
        vol.Required("off_name", default=values.get("off_name") or DEFAULT_OFF_NAME): str,
    })


def _clean(user_input: dict) -> tuple[str, bool, str] | None:
    """The three settings as they are kept, or None when the folder is not a path segment."""
    folder = str(user_input.get("folder") or "").strip()
    off = bool(user_input.get("off"))
    off_name = (str(user_input.get("off_name") or "").strip())[:64] or DEFAULT_OFF_NAME
    if not FOLDER_OK.match(folder):
        return None
    return folder, off, off_name


class SceneGallerySyncFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """One instance is all it takes."""

    VERSION = 1

    async def async_step_user(self, user_input: dict | None = None):
        if self._async_current_entries():
            return self.async_abort(reason="single_instance")
        errors: dict[str, str] = {}
        if user_input is not None:
            if (clean := _clean(user_input)) is not None:
                folder, off, off_name = clean
                return self.async_create_entry(
                    title="Scene Gallery Sync",
                    data={"folder": folder, "off": off, "off_name": off_name},
                )
            errors["folder"] = "invalid_folder"
        return self.async_show_form(step_id="user", data_schema=_form(True, {}), errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return SceneGallerySyncOptions(config_entry)


class SceneGallerySyncOptions(config_entries.OptionsFlow):
    """The folder can change; the tile's option says the same one. The off setting brings the
    off entities or takes them away; the off word renames them."""

    def __init__(self, config_entry) -> None:
        self._entry = config_entry

    async def async_step_init(self, user_input: dict | None = None):
        errors: dict[str, str] = {}
        current = {**self._entry.data, **self._entry.options}
        if user_input is not None:
            if (clean := _clean(user_input)) is not None:
                folder, off, off_name = clean
                self.hass.config_entries.async_update_entry(
                    self._entry,
                    data={"folder": folder, "off": off, "off_name": off_name},
                )
                return self.async_create_entry(title="", data={})
            errors["folder"] = "invalid_folder"
        return self.async_show_form(
            step_id="init", data_schema=_form(False, current), errors=errors
        )
