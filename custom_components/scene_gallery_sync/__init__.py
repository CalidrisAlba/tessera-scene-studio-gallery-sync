"""Scene Gallery Sync: the preset pictures of Scene Studio's scenes where a Tessera screen finds
them.

The Tessera "Scene gallery" tile shows a room's scenes as keys with their pictures, but a screen
may only show pictures Home Assistant itself serves (/local/, /api/image/serve/, /api/image_proxy/)
and refuses Scene Studio's own addresses (/api/scene_studio/...). This integration puts each saved
scene's preset picture where the tile finds it, in two ways:

    <config>/www/<folder>/<object id>.jpeg
        copied, for the tile's /local/ route (a stand-alone Tessera, running from Docker Compose).
    image.<object id>
        an image entity per scene, serving Scene Studio's file directly at
        /api/image_proxy/image.<object id> — the address that passes the add-on's Supervisor
        proxy, where /local/ cannot reach it. The tile's "Image entities" option uses them.

Both are kept in step when Home Assistant starts, when a scene entity is added or removed, and
about once a minute after Scene Studio's files change, so nothing has to be run by hand. The
`scene_gallery_sync.run` service syncs again at once. Only files this integration wrote are ever
removed again (when their scene is gone or renamed, when the folder changes, or when the
integration itself is removed: the entry's removal takes the files and the folder with it, and a
short note in the folder says the same for whoever finds it first).

With the "Lights-off keys" setting on, every saved scene also gets a scene entity that turns
exactly its lights off (scene.<scene>_off), and the tile gets a single off key (scene.gallery_off)
for the lights of every scene that ran since it last did; scene.py says the rest.
"""

from __future__ import annotations

import json
import logging
from datetime import timedelta
from pathlib import Path

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, Platform
from homeassistant.core import Event, HomeAssistant, ServiceCall, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_registry import EVENT_ENTITY_REGISTRY_UPDATED
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.helpers.storage import Store

from .const import (ALIAS_UNIQUE_ID, DEFAULT_FOLDER, DEFAULT_OFF_NAME, DOMAIN,
    FOLDER_OK, OFF_PREFIX, PICTURE_PREFIX, SCENE_PREFIX)

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
POLL = timedelta(seconds=60)  # a look at Scene Studio's files, only their timestamps
DEBOUNCE = 10.0               # seconds a burst of changes waits to become one copy
MAX_SIDE = 640                # pixels; a screen asks for a key-sized picture, larger buys nothing
JPEG_MAGIC = b"\xff\xd8\xff"
PLATFORMS = [Platform.IMAGE, Platform.SCENE]  # image.py: the picture entities; scene.py: the off ones

# The note the folder under www/ carries, so whoever finds it knows what it belongs to. It is
# looked for on every sync and written only when it is not there.
FOLDER_README = "README.md"
FOLDER_NOTE = """\
This folder belongs to the Home Assistant integration "Scene Gallery Sync"
(custom_components/scene_gallery_sync): it holds the preset pictures of Scene Studio's
scenes, one <scene>.jpeg per scene, for the "Scene gallery" tile of a Tessera screen.

The integration keeps the files in step with the scenes on its own and takes the folder
with it when the integration is removed. It is safe to delete this folder whenever the
integration (or the tile that shows the pictures) is gone for good.
"""

# The files whose change means a scene's picture may have changed.
WATCHED = (
    ".storage/scene_studio.saved_scenes",
    "custom_components/scene_studio/presets.json",
    "custom_components/scene_studio/userdata/custom/presets.json",
)


def _read_json(path: Path):
    """A JSON file read, or None when there is none or it cannot be read."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _saved_scenes(config: Path) -> list[dict]:
    """The saved scenes, from Scene Studio's storage (Home Assistant wraps it in "data")."""
    storage = _read_json(config / ".storage" / "scene_studio.saved_scenes") or {}
    data = storage.get("data") if isinstance(storage.get("data"), dict) else storage
    scenes = data.get("scenes") or []
    return scenes if isinstance(scenes, list) else []


def _preset_images(studio: Path) -> dict[str, str]:
    """Preset id -> image value, built-in first, custom presets and overrides on top.

    The same order Scene Studio loads them in (file_utils.load_preset_data).
    """
    builtin = _read_json(studio / "presets.json") or {}
    images = {p.get("id"): p.get("img") for p in builtin.get("presets") or [] if p.get("id")}
    custom = _read_json(studio / "userdata" / "custom" / "presets.json") or {}
    for preset in custom.get("presets") or []:
        if preset.get("id"):
            images[preset["id"]] = preset.get("img")
    for preset_id, override in (custom.get("overrides") or {}).items():
        if isinstance(override, dict) and override.get("img"):
            images[preset_id] = override["img"]
    return images


def _resolve_image(studio: Path, img: str) -> Path | None:
    """The file of an image value: the panel's user images, then the userdata assets, then the
    integration's own (Scene Studio looks in the same order, images.py)."""
    userdata = studio / "userdata" / "custom"
    if img.startswith("user/"):
        candidates = (userdata / "assets" / "user" / img[len("user/"):],)
    else:
        candidates = (userdata / "assets" / img, studio / "assets" / img)
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def _write_readme(directory: Path) -> None:
    """A short note in the folder, for whoever finds it without knowing what it is. Written
    once, never rewritten: the note says what the folder is, not what the sync found."""
    readme = directory / FOLDER_README
    try:
        if not readme.is_file():
            readme.write_text(FOLDER_NOTE, encoding="utf-8")
    except OSError:
        pass  # a folder that cannot hold the note still holds the pictures


def _remove_folder_when_empty(directory: Path) -> bool:
    """Take the folder away when only the note (or nothing) is left in it; files of anyone
    else keep it standing."""
    try:
        if not any(item.name != FOLDER_README for item in directory.iterdir()):
            (directory / FOLDER_README).unlink(missing_ok=True)
            directory.rmdir()
            return True
    except OSError:
        pass
    return False


def _write_picture(source: Path, target: Path) -> None:
    """A picture as a JPEG at the target: copied as it is when it already fits, else converted
    and brought down to MAX_SIDE (a PNG from the panel, an oversized photo). Without Pillow the
    bytes go over as they are."""
    raw = source.read_bytes()
    try:
        from PIL import Image
    except ImportError:
        target.write_bytes(raw)
        return
    if raw[:3] == JPEG_MAGIC:
        with Image.open(source) as image:
            if max(image.size) <= MAX_SIDE:
                target.write_bytes(raw)
                return
    with Image.open(source) as image:
        image = image.convert("RGB")
        image.thumbnail((MAX_SIDE, MAX_SIDE))
        image.save(target, "JPEG", quality=85)


class SceneGallerySync:
    """One config entry: watches Scene Studio and keeps the pictures where the tile finds
    them, as files under /local/ and as image entities."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.config = Path(hass.config.config_dir)
        self.studio = self.config / "custom_components" / "scene_studio"
        self._store = Store(hass, STORAGE_VERSION, DOMAIN)
        self._managed: dict[str, dict] = {}  # folder -> {file name: [source mtime, source size]}
        self._finger: tuple | None = None
        self._cancel_debounce = None
        self._pictures = None            # the image entities (image.py), set when they load
        self._scenes = None              # the off entities (scene.py), set when they load
        self._unsubscribe: list = []

    # ---- Setup and teardown ----

    async def async_setup(self) -> None:
        if (data := await self._store.async_load()) and isinstance(data, dict):
            self._managed = data.get("managed") or {}
        self.hass.services.async_register(DOMAIN, "run", self._service)
        self._unsubscribe = [
            self.hass.bus.async_listen(EVENT_ENTITY_REGISTRY_UPDATED, self._entity_changed),
            async_track_time_interval(self.hass, self._tick, POLL),
        ]
        if self.hass.is_running:
            self._schedule(0)
        else:
            self._unsubscribe.append(
                self.hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, self._started)
            )

    async def async_unload(self) -> None:
        self.hass.services.async_remove(DOMAIN, "run")
        while self._unsubscribe:
            self._unsubscribe.pop()()
        if self._cancel_debounce:
            self._cancel_debounce()
            self._cancel_debounce = None

    @callback
    def set_picture_platform(self, pictures) -> None:
        """The image entities of this entry (image.py); every sync keeps them in step."""
        self._pictures = pictures

    @callback
    def set_scene_platform(self, scenes) -> None:
        """The off entities of this entry (scene.py); every sync keeps them in step."""
        self._scenes = scenes

    @callback
    def _started(self, *args) -> None:
        self._schedule(0)

    @callback
    def _entity_changed(self, event: Event) -> None:
        """A scene entity added, renamed or removed: a picture may have to come or go."""
        if event.data.get("domain") == "scene":
            self._schedule()

    @callback
    def _tick(self, *args) -> None:
        """A look at Scene Studio's files (their timestamps only); a change copies again."""
        self.hass.async_create_task(self._async_tick())

    async def _async_tick(self) -> None:
        finger = await self.hass.async_add_executor_job(self._fingerprint)
        if self._finger is not None and finger != self._finger:
            self._schedule()
        self._finger = finger

    def _fingerprint(self) -> tuple:
        stats = []
        for name in WATCHED:
            path = self.config / name
            try:
                info = path.stat()
                stats.append((name, info.st_mtime_ns, info.st_size))
            except OSError:
                stats.append((name, None))
        assets = self.studio / "userdata" / "custom" / "assets"
        if assets.is_dir():
            for path in sorted(assets.rglob("*")):
                if path.is_file():
                    try:
                        info = path.stat()
                        stats.append((str(path.relative_to(self.config)), info.st_mtime_ns, info.st_size))
                    except OSError:
                        pass
        return tuple(stats)

    @callback
    def _schedule(self, delay: float = DEBOUNCE) -> None:
        if self._cancel_debounce:
            self._cancel_debounce()
        self._cancel_debounce = async_call_later(self.hass, delay, self._run_soon)

    @callback
    def _run_soon(self, *args) -> None:
        self._cancel_debounce = None
        self.hass.async_create_task(self.async_sync())

    async def _service(self, call: ServiceCall) -> None:
        """The run service: sync at once."""
        await self.async_sync()

    # ---- The sync ----

    def folder(self) -> str:
        """The folder under www/, the tile's "Picture folder" option."""
        for source in (self.entry.options, self.entry.data):
            if (value := source.get("folder")) and FOLDER_OK.match(str(value).strip()):
                return str(value).strip()
        return DEFAULT_FOLDER

    def off_enabled(self) -> bool:
        """The "Lights-off keys" setting: whether the off entities are wanted at all."""
        for source in (self.entry.options, self.entry.data):
            if "off" in source:
                return bool(source.get("off"))
        return False

    def off_name(self) -> str:
        """What the off entities are called ("<scene name> <off name>", the key that alone)."""
        for source in (self.entry.options, self.entry.data):
            if (name := str(source.get("off_name") or "").strip()):
                return name[:64]
        return DEFAULT_OFF_NAME

    def scene_entities(self) -> dict[str, str]:
        """Scene Studio's scenes by their id -> their entity id, from the registry."""
        registry = er.async_get(self.hass)
        return {
            entry.unique_id[len(SCENE_PREFIX):]: entry.entity_id
            for entry in registry.entities.values()
            if entry.entity_id.startswith("scene.")
            and (entry.unique_id or "").startswith(SCENE_PREFIX)
        }

    async def async_read_scenes(self) -> list[dict]:
        """Scene Studio's saved scenes, read fresh (an off key acts on what is there now)."""
        return await self.hass.async_add_executor_job(_saved_scenes, self.config)

    async def async_read_scene(self, scene_id: str) -> dict | None:
        """One saved scene by its id, read fresh; None when it is gone."""
        for scene in await self.async_read_scenes():
            if str(scene.get("id") or "") == str(scene_id):
                return scene
        return None

    async def async_sync(self) -> None:
        """One sync, at once: the scenes' entities from the registry, the files in the
        executor, the picture and off entities in step."""
        entities = self.scene_entities()
        copied, unchanged, broken, pruned, pictures, offs = await self.hass.async_add_executor_job(
            self._sync, entities
        )
        if self._pictures is not None:
            await self._pictures.reconcile(pictures)
        if self._scenes is not None:
            await self._scenes.reconcile(offs)
        await self._store.async_save({"managed": self._managed})
        self._finger = await self.hass.async_add_executor_job(self._fingerprint)
        if copied or broken or pruned:
            _LOGGER.info(
                "copied %d, %d unchanged, %d without a picture, %d removed; the tile finds "
                "them at /local/%s/<scene>.jpeg and as image entities at "
                "/api/image_proxy/image.<scene>",
                copied, unchanged, broken, pruned, self.folder(),
            )

    def _sync(self, entities: dict[str, str]) -> tuple:
        """One copy and the lists of the scenes' pictures and off keys (unique id, object id,
        name, file or scene id), in the executor: a scene with a preset picture gets a file
        under /local/ and an image entity, whether or not the copy worked; with the off setting
        on, every scene with an entity gets an off entity and the tile gets its single key."""
        folder = self.folder()
        target_dir = self.config / "www" / folder
        scenes = _saved_scenes(self.config)
        images = _preset_images(self.studio)
        copied = unchanged = broken = 0
        pictures: list[dict] = []
        offs: list[dict] = []
        # What a folder manages: file name -> the source picture's [mtime, size] it was copied
        # from, kept in the integration's own storage; a copy of the same source is none.
        record: dict = self._managed.setdefault(folder, {})
        wanted: set[str] = set()
        for scene in scenes:
            name = scene.get("name") or scene.get("id") or ""
            entity_id = entities.get(str(scene.get("id") or ""))
            if not entity_id:
                _LOGGER.warning("no scene entity for %r; skipped", str(name))
                broken += 1
                continue
            img = images.get(str(scene.get("preset_id") or ""))
            source = _resolve_image(self.studio, img) if isinstance(img, str) else None
            if not isinstance(img, str) or source is None:
                _LOGGER.warning("no picture for %r; the tile shows its name only", str(name))
                broken += 1
                continue
            object_id = entity_id[len("scene."):]
            pictures.append({
                "unique_id": PICTURE_PREFIX + entity_id,
                "object_id": object_id,
                "name": str(name),
                "path": source,
            })
            target = target_dir / (object_id + ".jpeg")
            wanted.add(target.name)
            try:
                info = source.stat()
                kept = record.get(target.name)
                if kept == [info.st_mtime_ns, info.st_size] and target.is_file():
                    unchanged += 1
                    continue
                target_dir.mkdir(parents=True, exist_ok=True)
                _write_picture(source, target)
                record[target.name] = [info.st_mtime_ns, info.st_size]
                copied += 1
            except OSError as err:
                _LOGGER.warning("could not copy %r: %s", str(name), err)
                broken += 1
        # The off keys, while the setting asks for them: one per scene with an entity (its
        # object id with _off, its name with the off word), and the single key that the tile
        # shows, which turns the lights of the scene that ran last off. A scene without a
        # picture still gets one; a scene without an entity cannot be named.
        if self.off_enabled():
            for scene in scenes:
                entity_id = entities.get(str(scene.get("id") or ""))
                if not entity_id:
                    continue
                name = str(scene.get("name") or scene.get("id") or "")
                offs.append({
                    "unique_id": OFF_PREFIX + str(scene.get("id") or ""),
                    "object_id": entity_id[len("scene."):] + "_off",
                    "name": f"{name} {self.off_name()}",
                    "scene_id": str(scene.get("id") or ""),
                })
            offs.append({
                "unique_id": ALIAS_UNIQUE_ID,
                "object_id": "gallery_off",
                "name": self.off_name(),
                "scene_id": None,
            })
        # The note in the folder, written once (an update from before the note also gets it:
        # its files are all "unchanged", so the copy above never runs).
        if target_dir.is_dir():
            _write_readme(target_dir)
        pruned = self._prune(folder, target_dir, record, wanted)
        return copied, unchanged, broken, pruned, pictures, offs

    def _prune(self, folder: str, target_dir: Path, record: dict, wanted: set[str]) -> int:
        """Takes only this integration's own files away: of the folder it manages, the ones no
        scene wants any more, and all of a folder it was told to leave (a changed setting)."""
        pruned = 0
        for name in list(record):
            if name in wanted:
                continue
            try:
                (target_dir / name).unlink(missing_ok=True)
                del record[name]
                pruned += 1
            except OSError as err:
                _LOGGER.warning("could not remove %s: %s", name, err)
        for old_folder, names in list(self._managed.items()):
            if old_folder == folder or not names:
                continue
            old_dir = self.config / "www" / old_folder
            for name in list(names):
                try:
                    (old_dir / name).unlink(missing_ok=True)
                    pruned += 1
                except OSError as err:
                    _LOGGER.warning("could not remove %s/%s: %s", old_folder, name, err)
            _remove_folder_when_empty(old_dir)
            self._managed[old_folder] = {}
        return pruned


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up from a config entry: watch Scene Studio and sync now.

    The entry is forwarded to its platforms (image.py, scene.py): Home Assistant never sets an
    integration's platforms up on its own, and without the forward the entities simply never
    come (nothing fails, nothing is logged).
    """
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = sync = SceneGallerySync(hass, entry)
    entry.async_on_unload(entry.add_update_listener(_updated))
    await sync.async_setup()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """The folder setting changed: sync into the new folder at once."""
    if (sync := hass.data.get(DOMAIN, {}).get(entry.entry_id)) is not None:
        sync._schedule(0)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Take the image platform down with the entry (a reload sets it up again after)."""
    unloaded = await hass.config_entries.async_unload_platforms(hass, entry, PLATFORMS)
    if (sync := hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)) is not None:
        await sync.async_unload()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """The entry goes for good (a removal, not a reload): take the files with it.

    A reload never comes here, so the pictures stay while the integration is restarted or its
    setting changes. Home Assistant removes the image entities by itself; what is ours here is
    what the record in the integration's own storage names: every file it copied, and the
    folder with them when nothing of anyone else is in it. The hook runs only while Home
    Assistant can still import the integration, so remove the entry (Settings → Devices &
    services) before uninstalling the files; the note in the folder says the rest.
    """
    store = Store(hass, STORAGE_VERSION, DOMAIN)
    data = await store.async_load()
    managed = data.get("managed") if isinstance(data, dict) else None
    if not managed:
        return
    removed = await hass.async_add_executor_job(
        _remove_pictures, Path(hass.config.config_dir), managed
    )
    await store.async_save({"managed": {}})
    if removed:
        _LOGGER.info("the integration goes: %d copied picture(s) removed under www/", removed)


def _remove_pictures(config: Path, managed: dict) -> int:
    """Every recorded file of every managed folder, and the folders when they run empty."""
    removed = 0
    for folder, names in managed.items():
        directory = config / "www" / folder
        for name in list(names or {}):
            try:
                (directory / name).unlink(missing_ok=True)
                removed += 1
            except OSError as err:
                _LOGGER.warning("could not remove %s/%s: %s", folder, name, err)
        _remove_folder_when_empty(directory)
    return removed
