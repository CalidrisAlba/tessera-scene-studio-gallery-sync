"""The scenes' preset pictures as image entities.

The Tessera add-on fetches a tile's pictures through the Supervisor's proxy, which passes paths
under /api/ alone (Tessera's own code says so), so an address under /local/ never arrives: the
add-on's log shows a 404 for http://supervisor/core/local/... and the tile shows its names only.
An image entity is served at /api/image_proxy/<entity id>, which does pass.

Every sync run keeps the entities in step with the scenes: one entity per scene with a preset
picture, its object id the scene's own (so the tile finds it at image.<scene>), serving Scene
Studio's file directly, nothing copied for it. The tile's "Image entities" option takes its
pictures from here.
"""

from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .const import DOMAIN, PICTURE_PREFIX

_LOGGER = logging.getLogger(__name__)

# What a picture entity says its bytes are, by the file's end; anything else is the image
# platform's own default (JPEG).
CONTENT_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
}


class ScenePicture(ImageEntity):
    """One scene's preset picture: the entity serves Scene Studio's own file."""

    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(self, hass: HomeAssistant, object_id: str, name: str, path: Path) -> None:
        """The picture of the scene whose object id `object_id` is, at `path`."""
        super().__init__(hass)
        self.object_id = object_id
        self._path = path
        self._attr_unique_id = PICTURE_PREFIX + f"scene.{object_id}"
        self._attr_name = name
        self._attr_content_type = CONTENT_TYPES.get(path.suffix.lower(), "image/jpeg")
        self._attr_image_last_updated = dt_util.utcnow()

    @property
    def suggested_object_id(self) -> str | None:
        """The scene's object id, so the entity id is image.<object id>. A property to
        override, not an attribute to set: Home Assistant's Entity defines it read-only."""
        return self.object_id

    def set_picture(self, name: str, path: Path) -> bool:
        """Another file or name of the same scene's picture; True when something changed."""
        if path == self._path and name == self._attr_name:
            return False
        self._path = path
        self._attr_name = name
        self._attr_content_type = CONTENT_TYPES.get(path.suffix.lower(), "image/jpeg")
        self._attr_image_last_updated = dt_util.utcnow()
        return True

    def image(self) -> bytes | None:
        """The picture's bytes, read from Scene Studio's own file."""
        try:
            return self._path.read_bytes()
        except OSError as err:
            _LOGGER.warning("picture of %r not readable: %s", self._attr_name, err)
            return None


class ScenePictures:
    """The picture entities of the entry, brought in step with the scenes by every sync."""

    def __init__(self, hass: HomeAssistant, async_add_entities) -> None:
        self.hass = hass
        self._async_add_entities = async_add_entities
        self._entities: dict[str, ScenePicture] = {}

    async def reconcile(self, pictures: list[dict]) -> None:
        """One entity per scene with a picture: add what is new, update what changed, remove
        the rest (a scene gone, renamed or without a picture any more)."""
        keep: dict[str, ScenePicture] = {}
        fresh: list[ScenePicture] = []
        for picture in pictures:
            entity = self._entities.pop(picture["unique_id"], None)
            if entity is None:
                entity = ScenePicture(self.hass, picture["object_id"], picture["name"],
                                       picture["path"])
                fresh.append(entity)
            elif entity.set_picture(picture["name"], picture["path"]):
                entity.async_write_ha_state()
            keep[picture["unique_id"]] = entity
        for entity in self._entities.values():
            await entity.async_remove()
        self._entities = keep
        if fresh:
            await self._async_add_entities(fresh)
        # The tile asks for image.<object id> by name: say it when the registry had to make
        # another one (an image entity of the same name was there first).
        registry = er.async_get(self.hass)
        for entity in fresh:
            entry = registry.async_get(entity.unique_id) if registry else None
            if entry is not None and entry.entity_id != f"image.{entity.object_id}":
                _LOGGER.warning(
                    "the picture entity of image.%s became %s; the tile cannot find it",
                    entity.object_id, entry.entity_id)


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities) -> None:
    """Set up the picture entities of this entry; the first sync fills them."""
    sync = hass.data[DOMAIN][entry.entry_id]
    platform = ScenePictures(hass, async_add_entities)
    sync.set_picture_platform(platform)
    await sync.async_sync()
