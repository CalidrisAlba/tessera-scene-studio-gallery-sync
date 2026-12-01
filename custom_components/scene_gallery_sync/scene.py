"""The "lights off" scene entities.

A Tessera "Scene gallery" tile can run any Home Assistant action, but it cannot know which lights
a scene belongs to: Scene Studio's scene entities carry no list of their lights. This platform
puts that knowledge where the state is, as scene entities, so they fit into the tile's slots:

    scene.<scene object id>_off
        one per saved scene: turns exactly that scene's lights off, and ends the dynamic or
        music scene on them first (Scene Studio keeps setting the lights while it runs).
    scene.gallery_off
        a single off key for the tile: turns the lights of every scene that ran since this key
        last did, so scenes whose lights do not overlap leave nothing on. Nothing ran since
        (or no scene ever ran) and the lights of all synced scenes go off, so a second tap
        leaves nothing on.

Which lights, and what to leave out, is read from Scene Studio's storage when the entity runs,
so a scene edited in the panel turns the right lights off without waiting for a sync. The
entities come and go with the integration's "Lights-off keys" setting and with the scenes.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from homeassistant.components.scene import Scene
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .const import ALIAS_UNIQUE_ID, DOMAIN, OFF_PREFIX, SCENE_PREFIX, STUDIO_DOMAIN, STUDIO_STOP

_LOGGER = logging.getLogger(__name__)


def _lights_of(hass: HomeAssistant, targets: Any, exclude: Any) -> list[str]:
    """The light entities of a scene's targets, groups resolved to their members, without the
    lights the scene itself leaves alone. Scene Studio's targets are light and group entities."""
    def collect(entity_ids: Any, into: set) -> None:
        for entity_id in entity_ids or []:
            if not isinstance(entity_id, str) or "." not in entity_id or entity_id in into:
                continue
            into.add(entity_id)
            if entity_id.split(".", 1)[0] == "group":
                state = hass.states.get(entity_id)
                collect((state.attributes.get("entity_id") if state else None) or [], into)

    wanted, unwanted = set(), set()
    collect((targets or {}).get("entity_id") if isinstance(targets, dict) else targets, wanted)
    collect(exclude, unwanted)
    return [
        entity_id for entity_id in wanted
        if entity_id.split(".", 1)[0] == "light" and entity_id not in unwanted
    ]


async def async_turn_scene_lights_off(hass: HomeAssistant, scene: dict) -> None:
    """One scene's lights off: its dynamic and music scenes end first, then the lights."""
    lights = _lights_of(hass, scene.get("targets"), scene.get("exclude"))
    if not lights:
        _LOGGER.warning("scene %r has no lights to turn off",
                         str(scene.get("name") or scene.get("id") or ""))
        return
    if hass.services.has_service(STUDIO_DOMAIN, STUDIO_STOP):
        targets = scene.get("targets")
        await hass.services.async_call(
            STUDIO_DOMAIN, STUDIO_STOP,
            {"targets": targets if isinstance(targets, dict) else {"entity_id": list(targets or [])}},
            blocking=True,
        )
    await hass.services.async_call("light", "turn_off", {"entity_id": lights}, blocking=True)


class SceneOff(Scene):
    """One saved scene's lights off, at scene.<scene object id>_off."""

    _attr_should_poll = False
    _attr_icon = "mdi:lightbulb-off"

    def __init__(self, sync, scene_id: str, object_id: str, name: str) -> None:
        super().__init__()
        self._sync = sync
        self._scene_id = scene_id
        self.object_id = object_id
        self._attr_unique_id = OFF_PREFIX + scene_id
        self._attr_name = name

    @property
    def suggested_object_id(self) -> str | None:
        """The scene's object id with _off: scene.<scene object id>_off. A property to
        override, not an attribute to set: Home Assistant's Entity defines it read-only."""
        return self.object_id

    def set_name(self, name: str) -> bool:
        """Another name for the same scene's off key; True when it changed."""
        if name == self._attr_name:
            return False
        self._attr_name = name
        return True

    async def async_activate(self, **kwargs: Any) -> None:
        """The scene's lights as they are now in Scene Studio, read fresh, turned off."""
        scene = await self._sync.async_read_scene(self._scene_id)
        if scene is None:
            _LOGGER.warning("scene %r is gone; its off key does nothing", self._scene_id)
            return
        await async_turn_scene_lights_off(self.hass, scene)


class SceneOffAlias(Scene):
    """The one off key of the tile: the lights of every scene that ran since the key last did.

    Home Assistant writes the moment a scene ran into its state, and this key's own state says
    when it last turned lights off. Whatever ran in between goes off, so scenes whose lights do
    not overlap leave nothing on; nothing ran since (or no scene ever ran), and every synced
    scene's lights go off, so a second tap leaves nothing on.
    """

    _attr_should_poll = False
    _attr_icon = "mdi:lightbulb-off"

    def __init__(self, sync, name: str) -> None:
        super().__init__()
        self._sync = sync
        self.object_id = "gallery_off"
        self._attr_unique_id = ALIAS_UNIQUE_ID
        self._attr_name = name
        self._last_run: datetime | None = None

    @property
    def suggested_object_id(self) -> str | None:
        """A fixed id: scene.gallery_off. A property to override, not an attribute to set:
        Home Assistant's Entity defines it read-only."""
        return self.object_id

    def set_name(self, name: str) -> bool:
        if name == self._attr_name:
            return False
        self._attr_name = name
        return True

    async def async_internal_added_to_hass(self) -> None:
        """The key's own last run, restored with its state: the scene base keeps the moment it
        ran, and Home Assistant gives it back after a restart."""
        await super().async_internal_added_to_hass()
        self._last_run = dt_util.parse_datetime(self.state) if self.state else None

    async def async_activate(self, **kwargs: Any) -> None:
        """The scenes that ran since this key last did (Home Assistant writes the moment a
        scene ran into its state; the key's own state says when it last ran): their lights
        off, each with its dynamic scene ended first. Nothing ran since (or no scene ever
        ran), and the lights of every synced scene go off."""
        # The scene base has already written this tap's moment into the state; it is the next
        # tap's cutoff, and what the key had is this tap's.
        self._last_run, cutoff = dt_util.parse_datetime(self.state), self._last_run
        scenes = await self._sync.async_read_scenes()
        if not scenes:
            _LOGGER.warning("no saved scenes; the off key does nothing")
            return
        entities = self._sync.scene_entities()
        ran: list[tuple[dict, datetime]] = []
        for scene in scenes:
            entity_id = entities.get(str(scene.get("id") or ""))
            state = self.hass.states.get(entity_id) if entity_id else None
            when = dt_util.parse_datetime(state.state) if state and state.state else None
            if when is not None:
                ran.append((scene, when))
        due = [scene for scene, when in ran if cutoff is None or when > cutoff]
        if due:
            _LOGGER.info("off: %d scene(s) ran since the key last did", len(due))
            for scene in due:
                await async_turn_scene_lights_off(self.hass, scene)
            return
        _LOGGER.info("no scene ran since the key last did; "
                     "the lights of all %d synced scenes go off", len(scenes))
        for scene in scenes:
            await async_turn_scene_lights_off(self.hass, scene)


class SceneOffs:
    """The off entities of the entry, brought in step by every sync: one per scene, plus the
    single key, while the setting is on; none of them while it is off."""

    _sync = None  # set by async_setup_entry: the entities read Scene Studio's storage through it

    def __init__(self, hass: HomeAssistant, async_add_entities) -> None:
        self.hass = hass
        self._async_add_entities = async_add_entities
        self._entities: dict[str, Scene] = {}

    async def reconcile(self, offs: list[dict]) -> None:
        """Add what is new, rename what changed, remove the rest (a scene gone, or the
        setting off): the tile's person adds the single key by hand, so say it when the
        registry had to give it another id."""
        keep: dict[str, Scene] = {}
        fresh: list[Scene] = []
        for off in offs:
            entity = self._entities.pop(off["unique_id"], None)
            if entity is None:
                entity = (SceneOffAlias(self._sync, off["name"]) if off["scene_id"] is None else
                          SceneOff(self._sync, off["scene_id"], off["object_id"], off["name"]))
                fresh.append(entity)
            elif entity.set_name(off["name"]):
                entity.async_write_ha_state()
            keep[off["unique_id"]] = entity
        registry = er.async_get(self.hass)
        for entity in self._entities.values():
            if registry is not None and entity.entity_id and registry.async_get(entity.entity_id):
                registry.async_remove(entity.entity_id)
            else:
                await entity.async_remove()
        self._entities = keep
        if fresh:
            await self._async_add_entities(fresh)
        # The tile's person adds the single key by hand: say it when the registry had to give
        # it another id (an entity of the same name was there first).
        for entity in fresh:
            entry = registry.async_get(entity.entity_id) if registry else None
            if entry is not None and entry.entity_id != f"scene.{entity.object_id}":
                _LOGGER.warning("the off entity of scene.%s became %s; the tile cannot find it",
                                entity.object_id, entry.entity_id)


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities) -> None:
    """Set up the off entities of this entry; the first sync fills them."""
    sync = hass.data[DOMAIN][entry.entry_id]
    platform = SceneOffs(hass, async_add_entities)
    platform._sync = sync
    sync.set_scene_platform(platform)
    await sync.async_sync()
