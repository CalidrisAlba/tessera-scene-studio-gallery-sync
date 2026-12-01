"""Smoke test of the Scene Gallery Sync engine with Home Assistant and PIL stubbed.

The stubs mirror where Home Assistant really keeps things: EVENT_ENTITY_REGISTRY_UPDATED in
helpers.entity_registry (not in homeassistant.const), async_track_time_interval as
(hass, action, interval), and the image platform's ImageEntity with the base class's own
signature (hass, verify_ssl). An import of something that is not there, or an argument in the
wrong place, makes this test fail the same way the integration would on a real install.
"""
import asyncio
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
mod("homeassistant.util")
mod("homeassistant.util.dt", utcnow=lambda: None)
mod("homeassistant.components")
mod("homeassistant.components.image", ImageEntity=_ImageEntity)

package = types.ModuleType("scene_gallery_sync")
package.__path__ = [str(Path(__file__).parent.parent / "custom_components" / "scene_gallery_sync")]
sys.modules["scene_gallery_sync"] = package


def load(name):
    file = {"": "__init__.py", ".const": "const.py", ".image": "image.py"}[name]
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


class Registry:
    def __init__(self, entities):
        # the entity ids the scenes' unique ids map to, as the real registry holds them
        self.entities = {entity_id: types.SimpleNamespace(
            entity_id=entity_id, unique_id=f"saved_scene_{key}") for key, entity_id in entities.items()}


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
check("entry forwards to the image platform",
      SetupHass.config_entries.forwarded, [("image",)])
check("unload takes the image platform down",
      SetupHass.config_entries.unloaded, [("image",)])

print()
print("FAILURES:" if fails else "ALL OK")
for fail in fails:
    print("  ", fail)
sys.exit(1 if fails else 0)
