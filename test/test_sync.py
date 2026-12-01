"""Smoke test of the Scene Gallery Sync engine with Home Assistant and PIL stubbed.

The stubs mirror where Home Assistant really keeps things: EVENT_ENTITY_REGISTRY_UPDATED in
helpers.entity_registry (not in homeassistant.const), async_track_time_interval as
(hass, action, interval), and the image platform's ImageEntity with the base class's own
signature (hass, verify_ssl). An import of something that is not there, or an argument in the
wrong place, makes this test fail the same way the integration would on a real install.
"""
import asyncio
import datetime as _datetime
import importlib.util
import json
import shutil
import sys
import time
import types
from pathlib import Path

ROOT = Path(__file__).parent / "ha-config"


def mod(name, **attrs):
    m = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(m, k, v)
    sys.modules[name] = m
    return m


class _Callback:
    def __call__(self, fn):
        return fn


class _Platform:
    """homeassistant.const.Platform: the enum of the platform names, as far as used."""

    IMAGE = "image"
    SCENE = "scene"


class _Img:
    def __init__(self):
        self.size = (100, 60)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def convert(self, mode):
        return self

    def thumbnail(self, box):
        pass

    def save(self, target, fmt=None, quality=None):
        Path(target).write_bytes(b"\xff\xd8\xff converted")


class _Store:
    """The storage helper as it keeps one record: in memory here, .storage/ on a real one."""

    DATA: dict = {}

    def __init__(self, hass, version, key):
        self.key = key

    async def async_load(self):
        return _Store.DATA.get(self.key)

    async def async_save(self, data):
        _Store.DATA[self.key] = data
        return None


def _track_time_interval(hass, action, interval):
    """Home Assistant's order: the action before the interval."""
    if not callable(action):
        raise TypeError("async_track_time_interval(hass, action, interval)")
    return lambda: None


class _ImageEntity:
    """The image platform's base class: its signature is (hass, verify_ssl). Entity's
    suggested_object_id is a read-only property in Home Assistant, so it is here: an
    assignment to it fails the way it would on a real install."""

    def __init__(self, hass, verify_ssl=False):
        self.hass = hass
        self.access_tokens = []

    @property
    def suggested_object_id(self):
        return None

    def async_write_ha_state(self):
        pass

    async def async_remove(self):
        pass


class _SceneEntity:
    """The scene platform's base class: an Entity, whose suggested_object_id is a read-only
    property in Home Assistant (an assignment fails the way it would on a real install). The
    service calls _async_activate, which records the moment of the run into .state before the
    scene's own async_activate runs, and async_internal_added_to_hass restores it after a
    restart, as the real Scene base does."""

    def __init__(self):
        self.hass = None
        self.entity_id = None
        self._attr_unique_id = None
        self._attr_name = None
        self._activated = None

    @property
    def suggested_object_id(self):
        return None

    @property
    def state(self):
        return self._activated

    def async_write_ha_state(self):
        pass

    async def async_remove(self):
        pass

    async def async_get_last_state(self):
        return getattr(self, "restored_state", None)

    async def async_internal_added_to_hass(self):
        last = await self.async_get_last_state()
        self._activated = getattr(last, "state", None)

    async def _async_activate(self, **kwargs):
        self._activated = _datetime.datetime.now(_datetime.timezone.utc).isoformat()
        self.async_write_ha_state()
        await self.async_activate(**kwargs)


mod("PIL")
mod("PIL.Image", open=lambda path: _Img())
mod("homeassistant")
mod("homeassistant.config_entries", ConfigEntry=object)
# as in the real homeassistant.const: no EVENT_ENTITY_REGISTRY_UPDATED here
mod("homeassistant.const", EVENT_HOMEASSISTANT_STARTED="start", Platform=_Platform)
mod("homeassistant.core", Event=object, HomeAssistant=object, ServiceCall=object,
    callback=_Callback())
mod("homeassistant.helpers")
# as in the real homeassistant.helpers.entity_registry: the event lives here; the registry
# itself is the one defined below (a stub of er.async_get here returns the same object)
_REGISTRY: dict = {"value": None}
mod("homeassistant.helpers.entity_registry", async_get=lambda hass: _REGISTRY["value"],
    EVENT_ENTITY_REGISTRY_UPDATED="entity_registry_updated")
mod("homeassistant.helpers.event", async_call_later=lambda hass, delay, action: (lambda: None),
    async_track_time_interval=_track_time_interval)
mod("homeassistant.helpers.storage", Store=_Store)
def _parse_datetime(value):
    """HA's dt_util.parse_datetime: None for what is not an ISO time, never an error."""
    try:
        return _datetime.datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None


mod("homeassistant.util")
mod("homeassistant.util.dt", utcnow=lambda: None, parse_datetime=_parse_datetime)
mod("homeassistant.components")
mod("homeassistant.components.image", ImageEntity=_ImageEntity)
mod("homeassistant.components.scene", Scene=_SceneEntity)

package = types.ModuleType("scene_gallery_sync")
package.__path__ = [str(Path(__file__).parent.parent / "custom_components" / "scene_gallery_sync")]
sys.modules["scene_gallery_sync"] = package


def load(name):
    file = {"": "__init__.py", ".const": "const.py", ".image": "image.py", ".scene": "scene.py"}[name]
    spec = importlib.util.spec_from_file_location(
        "scene_gallery_sync" + name,
        str(Path(__file__).parent.parent / "custom_components" / "scene_gallery_sync" / file),
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["scene_gallery_sync" + name] = module
    spec.loader.exec_module(module)
    return module


const = load(".const")
sgs = load("")
img = load(".image")
scn = load(".scene")


# ---- A synthetic Home Assistant config directory ----
if ROOT.exists():
    shutil.rmtree(ROOT)
studio = ROOT / "custom_components" / "scene_studio"
(studio / "userdata" / "custom" / "assets" / "user").mkdir(parents=True)
(ROOT / ".storage").mkdir()


def write(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else json.dumps(data).encode())


write(ROOT / ".storage" / "scene_studio.saved_scenes",
      {"version": 1, "data": {"scenes": [
          {"id": "s1", "name": "Cozy", "preset_id": "p1"},
          {"id": "s2", "name": "Bright", "preset_id": "p2"},
          {"id": "s3", "name": "My own", "preset_id": "custom_1"},
      ]}})
write(studio / "presets.json", {"presets": [{"id": "p1", "img": "cozy.jpeg"},
                                            {"id": "p2", "img": "bright.jpeg"}]})
write(studio / "assets" / "cozy.jpeg", b"\xff\xd8\xff builtin cozy")
write(studio / "assets" / "bright.jpeg", b"not a jpeg builtin")
write(studio / "userdata" / "custom" / "presets.json",
      {"presets": [{"id": "custom_1", "img": "user/pic.png"}],
       "overrides": {"p2": {"img": "user/bright2.png"}}})
write(studio / "userdata" / "custom" / "assets" / "user" / "pic.png", b"png picture")
write(studio / "userdata" / "custom" / "assets" / "user" / "bright2.png", b"png override")

ENTITIES = {"s1": "scene.cozy_room", "s2": "scene.bright_room", "s3": "scene.my_own"}


class Entry:
    data = {"folder": "scene-gallery"}
    options = {}
    entry_id = "test_entry"

    def async_on_unload(self, fn):
        pass

    def add_update_listener(self, fn):
        pass


class Config:
    config_dir = str(ROOT)


class Hass:
    config = Config()
    is_running = True


sync = sgs.SceneGallerySync(Hass(), Entry())


def run():
    return sync._sync(ENTITIES)


def folder_files():
    d = ROOT / "www" / "scene-gallery"
    return sorted(p.name for p in d.iterdir()) if d.is_dir() else []


fails = []


def check(label, got, want):
    if got != want:
        fails.append(f"{label}: got {got!r}, want {want!r}")
    print(("ok   " if got == want else "FAIL ") + label)


print("folder option:", sync.folder())
check("first sync copies 3", run()[:3], (3, 0, 0))
check("files there", folder_files(),
      ["README.md", "bright_room.jpeg", "cozy_room.jpeg", "my_own.jpeg"])
check("note in the folder", "Scene Gallery Sync"
      in (ROOT / "www/scene-gallery/README.md").read_text(), True)
check("jpeg copied as is",
      (ROOT / "www/scene-gallery/cozy_room.jpeg").read_bytes(), b"\xff\xd8\xff builtin cozy")
check("png converted", (ROOT / "www/scene-gallery/my_own.jpeg").read_bytes(),
      b"\xff\xd8\xff converted")
check("override wins", (ROOT / "www/scene-gallery/bright_room.jpeg").read_bytes(),
      b"\xff\xd8\xff converted")

check("second sync changes nothing", run()[:3], (0, 3, 0))

# the pictures of the same run: one per scene with a preset, named for its image entity
pictures = run()[4]
check("pictures for every scene", sorted(p["object_id"] for p in pictures),
      ["bright_room", "cozy_room", "my_own"])
check("picture unique ids", sorted(p["unique_id"] for p in pictures),
      [f"scene_gallery_sync_picture_scene.{n}" for n in
       ["bright_room", "cozy_room", "my_own"]])
check("picture entity serves the source file",
      next(p for p in pictures if p["object_id"] == "cozy_room")["path"].read_bytes(),
      b"\xff\xd8\xff builtin cozy")

# the picture entities of the image platform: added, updated, removed with the scenes
added = []


async def _add(entities):
    added.extend(entities)


class PictureHass:
    config = Config()
    is_running = True


platform = img.ScenePictures(PictureHass(), _add)


async def _reconcile(pics):
    await platform.reconcile(pics)


asyncio.run(_reconcile(pictures))
check("entities added once", len(added), 3)
check("entity ids suggested",
      sorted(e.suggested_object_id for e in added), ["bright_room", "cozy_room", "my_own"])
check("entity serves the file", added[0].image() is not None, True)
check("platform keeps them", sorted(platform._entities), sorted(p["unique_id"] for p in pictures))

asyncio.run(_reconcile([p for p in pictures if p["object_id"] != "bright_room"]))
check("nothing added twice", len(added), 3)
check("removed scene's entity gone", sorted(platform._entities),
      sorted(p["unique_id"] for p in pictures if p["object_id"] != "bright_room"))

# a scene deleted in Scene Studio: its entity and its file are gone together
write(ROOT / ".storage" / "scene_studio.saved_scenes",
      {"version": 1, "data": {"scenes": [
          {"id": "s1", "name": "Cozy", "preset_id": "p1"},
          {"id": "s3", "name": "My own", "preset_id": "custom_1"},
      ]}})
check("scene gone: one pruned", run()[:4], (0, 2, 0, 1))
check("pruned from disk", folder_files(), ["README.md", "cozy_room.jpeg", "my_own.jpeg"])

# the folder option changes: the old folder is emptied, the new one filled
time.sleep(0.01)
Entry.data = {"folder": "gallery2"}
write(studio / "assets" / "cozy.jpeg", b"\xff\xd8\xff builtin cozy v2")
write(ROOT / ".storage" / "scene_studio.saved_scenes",
      {"version": 1, "data": {"scenes": [
          {"id": "s1", "name": "Cozy", "preset_id": "p1"},
          {"id": "s2", "name": "Bright", "preset_id": "p2"},
          {"id": "s3", "name": "My own", "preset_id": "custom_1"},
      ]}})
check("new folder: 3 copied, 2 old pruned", run()[:4], (3, 0, 0, 2))
check("new folder files", sorted(p.name for p in (ROOT / "www" / "gallery2").iterdir()),
      ["README.md", "bright_room.jpeg", "cozy_room.jpeg", "my_own.jpeg"])
check("old folder gone with its note", folder_files(), [])
check("changed source copied again",
      (ROOT / "www/gallery2/cozy_room.jpeg").read_bytes(), b"\xff\xd8\xff builtin cozy v2")
check("record moved folders", sorted(sync._managed), ["gallery2", "scene-gallery"])

# the fingerprint changes when Scene Studio's files change
before = sync._fingerprint()
time.sleep(0.01)
write(studio / "userdata" / "custom" / "assets" / "user" / "pic.png", b"png picture v2")
check("fingerprint sees the change", sync._fingerprint() != before, True)


# ---- The lights-off keys ----

# the setting is off by default: no off entities are wanted
check("off keys off by default", run()[5], [])

# the setting on: scenes with targets, a fresh fixture
write(ROOT / ".storage" / "scene_studio.saved_scenes",
      {"version": 1, "data": {"scenes": [
          {"id": "s1", "name": "Cozy", "preset_id": "p1",
           "targets": {"entity_id": ["light.room", "group.living"]}, "exclude": ["light.desk"]},
          {"id": "s2", "name": "Bright", "preset_id": "p2",
           "targets": {"entity_id": ["light.bright_1"]}},
      ]}})
Entry.data = {"folder": "gallery2", "off": True, "off_name": "Aus"}
offs = run()[5]
check("off key per scene and the single key",
      sorted((o["unique_id"], o["object_id"]) for o in offs),
      [("scene_gallery_sync_off_alias", "gallery_off"),
       ("scene_gallery_sync_off_s1", "cozy_room_off"),
       ("scene_gallery_sync_off_s2", "bright_room_off")])
check("off names", {o["object_id"]: o["name"] for o in offs},
      {"gallery_off": "Aus", "cozy_room_off": "Cozy Aus", "bright_room_off": "Bright Aus"})
check("the alias carries no scene of its own",
      [o["scene_id"] for o in offs if o["object_id"] == "gallery_off"], [None])
Entry.data = {"folder": "gallery2", "off": False}
check("the setting off wants none", run()[5], [])


class OffSync:
    """What the off entities ask of the sync: the scenes read fresh, their entities."""

    def __init__(self, scenes, entities=None):
        self._scenes = scenes
        self._entities = entities or {}

    async def async_read_scenes(self):
        return self._scenes

    async def async_read_scene(self, scene_id):
        return next((s for s in self._scenes if str(s.get("id")) == str(scene_id)), None)

    def scene_entities(self):
        return self._entities


class OffServices:
    def __init__(self):
        self.calls = []
        self.available = set()

    def has_service(self, domain, name):
        return (domain, name) in self.available

    async def async_call(self, domain, name, data, blocking=False):
        self.calls.append((domain, name, data))


class OffHass:
    """What the off entities ask of Home Assistant: service calls and group members."""

    def __init__(self):
        self.services = OffServices()
        self.states = types.SimpleNamespace(get=lambda entity_id: self._states.get(entity_id))
        self._states = {}

    def state(self, entity_id, state, members=None):
        self._states[entity_id] = types.SimpleNamespace(
            state=state, attributes={"entity_id": members} if members else {})


SCENES = [
    {"id": "s1", "name": "Cozy", "targets": {"entity_id": ["light.room", "group.living"]},
     "exclude": ["light.desk"]},
    {"id": "s2", "name": "Bright", "targets": {"entity_id": ["light.bright_1"]}},
]


def scene_off_call(hass):
    """One off entity run: what it called. Scene Studio there and its group members resolved."""
    entity = scn.SceneOff(OffSync(SCENES), "s1", "cozy_room_off", "Cozy Aus")
    entity.hass = hass
    hass.state("group.living", "on", members=["light.living_1", "light.living_2"])
    asyncio.run(entity.async_activate())
    return hass.services.calls


hass = OffHass()
hass.services.available.add(("scene_studio", "stop_dynamic_scenes_for_targets"))
calls = scene_off_call(hass)
check("dynamic scenes end first",
      calls[0][:2], ("scene_studio", "stop_dynamic_scenes_for_targets"))
check("the scene's own targets go to the stop",
      calls[0][2], {"targets": SCENES[0]["targets"]})
check("the lights off, groups resolved, the excluded one alone",
      calls[1][:2], ("light", "turn_off"))
check("the right lights", sorted(calls[1][2]["entity_id"]),
      ["light.living_1", "light.living_2", "light.room"])
check("two calls, nothing else", len(calls), 2)

hass = OffHass()  # no Scene Studio: the stop is left out, the lights still go off
calls = scene_off_call(hass)
check("without Scene Studio: the lights alone",
      [call[:2] for call in calls], [("light", "turn_off")])

hass = OffHass()  # a scene with no lights: a warning, nothing called
entity = scn.SceneOff(OffSync([{"id": "s9", "name": "No lights", "targets": {}}]),
                      "s9", "no_lights_off", "No lights Aus")
entity.hass = hass
asyncio.run(entity.async_activate())
check("no lights: no call", hass.services.calls, [])

# a scene gone from Scene Studio: its off key does nothing
hass = OffHass()
entity = scn.SceneOff(OffSync([]), "s1", "cozy_room_off", "Cozy Aus")
entity.hass = hass
asyncio.run(entity.async_activate())
check("scene gone: no call", hass.services.calls, [])


# the single key: every scene that ran since the key last did
def alias_call(hass, entities, states, ran_before=None):
    """The alias run with the given entity map and states (ran_before: the moment the key
    last ran, as a restart would restore it): the entity and what it called."""
    entity = scn.SceneOffAlias(OffSync(SCENES, entities), "Aus")
    entity.hass = hass
    if ran_before is not None:
        entity.restored_state = types.SimpleNamespace(state=ran_before)
        asyncio.run(entity.async_internal_added_to_hass())
    for entity_id, state in states.items():
        hass.state(entity_id, state)
    asyncio.run(entity._async_activate())
    return entity, hass.services.calls


# both scenes ran, the key never did: both go off, each with its stop first
hass = OffHass()
hass.services.available.add(("scene_studio", "stop_dynamic_scenes_for_targets"))
hass.state("group.living", "on", members=["light.living_1", "light.living_2"])
entity, calls = alias_call(hass, {"s1": "scene.cozy_room", "s2": "scene.bright_room"},
                           {"scene.cozy_room": "2026-11-01T10:00:00+00:00",
                            "scene.bright_room": "2026-12-01T09:00:00+00:00"})
check("scenes that ran, key never: both lights",
      sorted(sum((c[2]["entity_id"] for c in calls if c[:2] == ("light", "turn_off")), [])),
      ["light.bright_1", "light.living_1", "light.living_2", "light.room"])
check("a stop for each of them",
      sorted(c[2]["targets"]["entity_id"][0] for c in calls
             if c[:2] == ("scene_studio", "stop_dynamic_scenes_for_targets")),
      ["light.bright_1", "light.room"])
check("the key keeps its own moment", _parse_datetime(entity.state) is not None, True)

# only the scene that ran after the key goes off: the older one was off already
hass = OffHass()
hass.state("group.living", "on", members=["light.living_1", "light.living_2"])
_, calls = alias_call(hass, {"s1": "scene.cozy_room", "s2": "scene.bright_room"},
                      {"scene.cozy_room": "2026-11-02T10:00:00+00:00",   # ran after the key
                       "scene.bright_room": "2026-11-01T09:00:00+00:00"},  # before it
                      ran_before="2026-11-01T10:00:00+00:00")
check("the scene that ran since the key",
      sorted(sum((c[2]["entity_id"] for c in calls if c[:2] == ("light", "turn_off")), [])),
      ["light.living_1", "light.living_2", "light.room"])

# nothing ran since the key: a second tap, every scene's lights
hass = OffHass()
hass.state("group.living", "on", members=["light.living_1", "light.living_2"])
_, calls = alias_call(hass, {"s1": "scene.cozy_room", "s2": "scene.bright_room"},
                      {"scene.cozy_room": "2026-11-01T10:00:00+00:00",
                       "scene.bright_room": "2026-12-01T09:00:00+00:00"},
                      ran_before="2026-12-01T10:00:00+00:00")  # after both of them
check("a second tap: every scene's lights",
      sorted(sum((c[2]["entity_id"] for c in calls if c[:2] == ("light", "turn_off")), [])),
      ["light.bright_1", "light.living_1", "light.living_2", "light.room"])

# no scene ever ran: every scene's lights
hass = OffHass()
hass.state("group.living", "on", members=["light.living_1", "light.living_2"])
_, calls = alias_call(hass, {"s1": "scene.cozy_room", "s2": "scene.bright_room"},
                      {"scene.cozy_room": "unavailable"})
check("no scene ran: every scene's lights",
      sorted(sum((c[2]["entity_id"] for c in calls if c[:2] == ("light", "turn_off")), [])),
      ["light.bright_1", "light.living_1", "light.living_2", "light.room"])


# the object ids the tile needs, and the read-only property that keeps them honest
entity = scn.SceneOff(OffSync(SCENES), "s1", "cozy_room_off", "Cozy Aus")
check("off entity's object id", entity.suggested_object_id, "cozy_room_off")
check("off entity's unique id", entity._attr_unique_id, "scene_gallery_sync_off_s1")
entity = scn.SceneOffAlias(OffSync(SCENES), "Aus")
check("the alias's object id", entity.suggested_object_id, "gallery_off")
check("the alias's unique id", entity._attr_unique_id, "scene_gallery_sync_off_alias")
try:
    entity.suggested_object_id = "nope"  # read-only in Home Assistant, so here too
    check("suggested_object_id stays read-only", False, True)
except AttributeError:
    check("suggested_object_id stays read-only", True, True)


# the off entities come and go with the scenes and the setting
class Registry:
    def __init__(self, entities):
        # the entity ids the scenes' unique ids map to, as the real registry holds them
        self.entities = {entity_id: types.SimpleNamespace(
            entity_id=entity_id, unique_id=f"saved_scene_{key}") for key, entity_id in entities.items()}


class Registry2(Registry):
    def async_get(self, entity_id):
        return self.entities.get(entity_id)

    def async_remove(self, entity_id):
        self.entities.pop(entity_id, None)


_REGISTRY["value"] = Registry2(ENTITIES)
offs_platform = scn.SceneOffs(PictureHass(), _add)
offs_platform._sync = OffSync(SCENES)
asyncio.run(offs_platform.reconcile(offs_now := [
    {"unique_id": "scene_gallery_sync_off_s1", "object_id": "cozy_room_off",
     "name": "Cozy Aus", "scene_id": "s1"},
    {"unique_id": "scene_gallery_sync_off_alias", "object_id": "gallery_off",
     "name": "Aus", "scene_id": None},
]))
check("off entities added", sorted(type(e).__name__ for e in added[-2:]),
      ["SceneOff", "SceneOffAlias"])
asyncio.run(offs_platform.reconcile([offs_now[1]]))
check("the gone scene's off entity removed", sorted(offs_platform._entities),
      ["scene_gallery_sync_off_alias"])
asyncio.run(offs_platform.reconcile([]))
check("the setting off removes the rest", sorted(offs_platform._entities), [])

# a scene without an entity and one without a picture: warnings, no crash
write(ROOT / ".storage" / "scene_studio.saved_scenes",
      {"version": 1, "data": {"scenes": [
          {"id": "s1", "name": "Cozy", "preset_id": "p1"},
          {"id": "s9", "name": "No entity", "preset_id": "p1"},
          {"id": "s3", "name": "No preset", "preset_id": ""},
      ]}})
result = run()
check("broken counted", (result[0], result[2]), (0, 2))
check("broken scene file left", sorted(p.name for p in (ROOT / "www" / "gallery2").iterdir()),
      ["README.md", "cozy_room.jpeg"])
check("broken scenes get no picture entity", [p["object_id"] for p in result[4]], ["cozy_room"])

# the setup a config entry goes through: the service, the listeners, the first copy
class Bus:
    def __init__(self):
        self.listened = []

    def async_listen(self, name, fn):
        self.listened.append(name)
        return lambda: None

    def async_listen_once(self, name, fn):
        self.listened.append(name)
        return lambda: None


class Services:
    def __init__(self):
        self.registered = []

    def async_register(self, domain, name, fn):
        self.registered.append((domain, name))

    def async_remove(self, domain, name):
        pass


_REGISTRY["value"] = Registry(ENTITIES)


class ConfigEntries:
    """Home Assistant's config manager as far as the integration touches it: the entry's
    platforms are forwarded on setup and unloaded on unload (nothing sets them up alone)."""

    def __init__(self):
        self.forwarded = []
        self.unloaded = []

    async def async_forward_entry_setups(self, entry, platforms):
        self.forwarded.append(tuple(platforms))

    async def async_unload_platforms(self, hass, entry, platforms):
        self.unloaded.append(tuple(platforms))
        return True


class SetupHass:
    config = Config()
    is_running = True
    bus = Bus()
    services = Services()
    data = {}
    config_entries = ConfigEntries()

    async def async_add_executor_job(self, fn, *args):
        return fn(*args)

    def async_create_task(self, coro):
        coro.close()

    class _er:
        @staticmethod
        def async_get(hass):
            return Registry(ENTITIES)

    er = _er()


async def exercise_setup():
    sync2 = sgs.SceneGallerySync(SetupHass(), Entry())
    await sync2.async_setup()
    await sync2.async_unload()
    return sync2


sync2 = asyncio.run(exercise_setup())
check("service registered", tuple(SetupHass.services.registered),
      (("scene_gallery_sync", "run"),))
check("watches the registry, the clock and the start",
      sorted(SetupHass.bus.listened), ["entity_registry_updated"])
check("setup does not touch anything yet", sorted(p.name for p in (ROOT / "www" / "gallery2").iterdir()),
      ["README.md", "cozy_room.jpeg"])


# the entry is removed for good (not a reload): the copied files and the folder go with it
async def exercise_remove():
    sync3 = sgs.SceneGallerySync(SetupHass(), Entry())
    await sync3.async_sync()
    await sgs.async_remove_entry(SetupHass(), Entry())


asyncio.run(exercise_remove())
check("entry removed: picture gone",
      (ROOT / "www" / "gallery2" / "cozy_room.jpeg").is_file(), False)
check("entry removed: folder and note gone", (ROOT / "www" / "gallery2").is_dir(), False)
check("entry removed: record cleared", _Store.DATA.get("scene_gallery_sync"), {"managed": {}})


# the entry's own hooks: Home Assistant never sets an integration's platforms up alone, so
# the entry has to forward to the image platform (nothing else makes the entities appear)
async def exercise_entry_hooks():
    ok = await sgs.async_setup_entry(SetupHass(), Entry())
    back = await sgs.async_unload_entry(SetupHass(), Entry())
    return ok, back


ok, back = asyncio.run(exercise_entry_hooks())
check("entry sets up and unloads", (ok, back), (True, True))
check("entry forwards to the image and scene platforms",
      SetupHass.config_entries.forwarded, [("image", "scene")])
check("unload takes both platforms down",
      SetupHass.config_entries.unloaded, [("image", "scene")])

print()
print("FAILURES:" if fails else "ALL OK")
for fail in fails:
    print("  ", fail)
sys.exit(1 if fails else 0)
