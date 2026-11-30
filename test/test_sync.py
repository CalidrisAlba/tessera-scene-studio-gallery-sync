"""Smoke test of the Scene Gallery Sync engine with Home Assistant and PIL stubbed."""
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


mod("PIL")
mod("PIL.Image", open=lambda path: _Img())
mod("homeassistant")
mod("homeassistant.config_entries", ConfigEntry=object)
mod("homeassistant.const", EVENT_ENTITY_REGISTRY_UPDATED="event", EVENT_HOMEASSISTANT_STARTED="start")
mod("homeassistant.core", Event=object, HomeAssistant=object, ServiceCall=object,
    callback=_Callback())
mod("homeassistant.helpers")
mod("homeassistant.helpers.entity_registry", async_get=lambda hass: None)
mod("homeassistant.helpers.event", async_call_later=lambda *args: (lambda: None),
    async_track_time_interval=lambda *args: (lambda: None))
mod("homeassistant.helpers.storage", Store=lambda *args, **kwargs: None)

package = types.ModuleType("scene_gallery_sync")
package.__path__ = [str(Path(__file__).parent.parent / "custom_components" / "scene_gallery_sync")]
sys.modules["scene_gallery_sync"] = package

spec_const = importlib.util.spec_from_file_location(
    "scene_gallery_sync.const",
    str(Path(__file__).parent.parent / "custom_components" / "scene_gallery_sync" / "const.py"),
)
const = importlib.util.module_from_spec(spec_const)
sys.modules["scene_gallery_sync.const"] = const
spec_const.loader.exec_module(const)

spec = importlib.util.spec_from_file_location(
    "scene_gallery_sync",
    str(Path(__file__).parent.parent / "custom_components" / "scene_gallery_sync" / "__init__.py"),
)
sgs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sgs)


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
check("files there", folder_files(), ["bright_room.jpeg", "cozy_room.jpeg", "my_own.jpeg"])
check("jpeg copied as is",
      (ROOT / "www/scene-gallery/cozy_room.jpeg").read_bytes(), b"\xff\xd8\xff builtin cozy")
check("png converted", (ROOT / "www/scene-gallery/my_own.jpeg").read_bytes(),
      b"\xff\xd8\xff converted")
check("override wins", (ROOT / "www/scene-gallery/bright_room.jpeg").read_bytes(),
      b"\xff\xd8\xff converted")

check("second sync changes nothing", run()[:3], (0, 3, 0))

# a scene deleted in Scene Studio: its entity and its file are gone together
write(ROOT / ".storage" / "scene_studio.saved_scenes",
      {"version": 1, "data": {"scenes": [
          {"id": "s1", "name": "Cozy", "preset_id": "p1"},
          {"id": "s3", "name": "My own", "preset_id": "custom_1"},
      ]}})
check("scene gone: one pruned", run(), (0, 2, 0, 1))
check("pruned from disk", folder_files(), ["cozy_room.jpeg", "my_own.jpeg"])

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
check("new folder: 3 copied, 2 old pruned", run(), (3, 0, 0, 2))
check("new folder files", sorted(p.name for p in (ROOT / "www" / "gallery2").iterdir()),
      ["bright_room.jpeg", "cozy_room.jpeg", "my_own.jpeg"])
check("old folder empty", folder_files(), [])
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
      ["cozy_room.jpeg"])

print()
print("FAILURES:" if fails else "ALL OK")
for fail in fails:
    print(" ", fail)
sys.exit(1 if fails else 0)
