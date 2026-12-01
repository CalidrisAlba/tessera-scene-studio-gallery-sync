# Scene Gallery Sync

A small [Home Assistant](https://www.home-assistant.io) integration that keeps the preset pictures
of [Scene Studio](https://github.com/andrejem/scene-studio)'s saved scenes where a
[Tessera](https://github.com/MaxGramser/homeassistant_espscreen) screen finds them, with nothing to
run by hand: it fills the pictures of the
[**Scene gallery** tile](https://github.com/CalidrisAlba/tessera-scene-studio-gallery).

Tessera screens may only show pictures Home Assistant itself serves (`/local/`, `/api/image/serve/`,
`/api/image_proxy/`) and refuse Scene Studio's own addresses. This integration offers each saved
scene's preset picture in two ways:

```
<config>/www/<folder>/<scene object id>.jpeg
```

copied there, for the tile's `/local/` route, and

```
image.<scene object id>
```

an image entity per scene, serving the preset picture at
`/api/image_proxy/image.<scene object id>`, nothing copied for it.

**Which one the tile needs:** under the Tessera *add-on* (HAOS, Supervised) the app fetches
pictures through the Supervisor's proxy, which passes paths under `/api/` alone, so `/local/...`
never arrives and the add-on's log shows a 404 for `http://supervisor/core/local/...`. There the
tile's **Image entities** option has to be on. A Tessera running from
[Docker Compose](https://github.com/MaxGramser/homeassistant_espscreen/blob/main/docs/DOCKER.md)
talks to Home Assistant directly and can use either route.

## What it does

- Copies the pictures to `www/` once Home Assistant has started.
- Creates one `image.<scene object id>` entity per scene with a preset picture, and keeps both
  in step: again when a scene entity is added or removed, and within about a minute after Scene
  Studio's files change (a scene saved, an image replaced in the panel) or when the folder option
  changes.
- With *Lights-off keys* on: one `scene.<scene>_off` entity per scene, and `scene.gallery_off`
  for the tile, the off key of every scene that ran since it last did (see below).
- Converts copied pictures that are not JPEG (the panel's PNG uploads) and brings them down to a
  key-sized 640 pixels; the image entities serve Scene Studio's own files as they are.
- Removes only files and entities it created itself, when their scene is gone or renamed, when
  the folder changed, or when the integration itself is removed: the entry's removal takes the
  copied files and the folder with it. The folder carries a short `README.md` saying the same,
  for whoever finds it without knowing what it is.
- Offers the `scene_gallery_sync.run` service to sync at once.

Scene Studio is read, never changed. Nothing of the tile is configured here: the folder option has
to agree with the tile's *Picture folder* option, that is all.

## Lights-off keys

A tile can run any Home Assistant action, but it cannot know which lights belong to a scene:
Scene Studio's scene entities carry no list of their lights. With **Lights-off keys** on, this
integration adds that knowledge as scene entities, which fit straight into the tile's slots:

- `scene.<scene>_off` — one per saved scene. Turning it on ends the dynamic or music scene on
  exactly that scene's lights first (Scene Studio's `stop_dynamic_scenes_for_targets`, so a
  cycling scene cannot switch them back on), then turns the lights off — the scene's own targets,
  groups resolved, its *Don't control* lights left alone. Which lights, is read fresh from Scene
  Studio when the key runs.
- `scene.gallery_off` — the single off key for the tile: it turns the lights of every scene
  that ran since this key last did (Home Assistant writes the time into a scene entity's state
  when it runs, and the key's own state says when it last turned lights off), so scenes whose
  lights do not overlap leave nothing on. Nothing ran since — a second tap — or no scene ever
  ran, and the lights of all synced scenes go off.

Add `scene.gallery_off` to the tile like any other scene (a slot in the tile's options, or the
tile's own entity). The per-scene `..._off` entities are there too, for anyone who wants a key
for one scene alone. The **Word of the off keys** setting says what they are called — the single
key carries it as its name, the per-scene ones as `<scene name> <word>`.

## Set up

1. Settings → **Marketplace** (HACS before Home Assistant 2026.11): the three dots at the top
   right → *Custom repositories*, add
   `https://github.com/CalidrisAlba/tessera-scene-studio-gallery-sync`, category *Integration*.
2. Back in the Marketplace, search for "Scene Gallery Sync" and install it; the setup flow starts
   by itself (otherwise Settings → Devices & services → *Add integration* → **Scene Gallery
   Sync**). The settings are the folder under `www/` (keep the default unless you changed the
   tile's *Picture folder* option) and the lights-off keys of the section above.

By hand: copy `custom_components/scene_gallery_sync/` to `<config>/custom_components/`, restart
Home Assistant, then Settings → Devices & services → *Add integration* → **Scene Gallery Sync**.

For a sync without Home Assistant running (a new installation, offline) the plugin's repository
also carries the standalone script `scripts/sync_scene_images.py`, which copies to `www/` from a
shell.

`test/test_sync.py` exercises the copy logic and the image entities against a made-up config
directory, with Home Assistant and Pillow stubbed, so it runs anywhere:
`python3 test/test_sync.py`.

## Uninstall

Remove the integration's entry first (Settings → Devices & services → **Scene Gallery Sync** →
the trash can, or *Remove integration* during HACS' uninstall): its removal also deletes the
pictures it copied under `www/` and takes the folder with it, together with its image entities.
Only when the files are uninstalled before the entry (so the cleanup cannot run any more) is
anything left behind, and then the folder's `README.md` says it is safe to delete the folder by
hand.

## With thanks

This integration only stands on the work of others:
[Tessera](https://github.com/MaxGramser/homeassistant_espscreen) by
[MaxGramser](https://github.com/MaxGramser), and
[Scene Studio](https://github.com/andrejem/scene-studio) by
[andrejem](https://github.com/andrejem). Thank you both.

## License

MIT, see [LICENSE](LICENSE).
