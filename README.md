# Scene Gallery Sync

A small [Home Assistant](https://www.home-assistant.io) integration that keeps the preset pictures
of [Scene Studio](https://github.com/andrejem/scene-studio)'s saved scenes where a
[Tessera](https://github.com/MaxGramser/homeassistant_espscreen) screen finds them, with nothing to
run by hand: it fills the picture folder of the
[**Scene gallery** tile](https://github.com/CalidrisAlba/tessera-scene-studio-gallery).

Tessera screens may only show pictures Home Assistant itself serves (`/local/`, `/api/image/serve/`,
`/api/image_proxy/`) and refuse Scene Studio's own addresses. This integration copies each saved
scene's preset picture to

```
<config>/www/<folder>/<scene object id>.jpeg
```

(the tile's *Picture folder* option says the same `<folder>`, `scene-gallery` by default), so the
[Scene gallery tile](https://github.com/CalidrisAlba/tessera-scene-studio-gallery) shows it at
`/local/<folder>/<scene>.jpeg`.

## What it does

- Copies the pictures once Home Assistant has started.
- Copies again when a scene entity is added or removed, and within about a minute after Scene
  Studio's files change (a scene saved, an image replaced in the panel) or when the folder option
  changes.
- Converts pictures that are not JPEG (the panel's PNG uploads) and brings them down to a
  key-sized 640 pixels.
- Removes only files it wrote itself, when their scene is gone or renamed or the folder changed.
- Offers the `scene_gallery_sync.run` service to copy at once.

Scene Studio is read, never changed. Nothing of the tile is configured here: the folder option has
to agree with the tile's *Picture folder* option, that is all.

## Set up

1. Settings → **Marketplace** (HACS before Home Assistant 2026.11): the three dots at the top
   right → *Custom repositories*, add
   `https://github.com/CalidrisAlba/tessera-scene-studio-gallery-sync`, category *Integration*.
2. Back in the Marketplace, search for "Scene Gallery Sync" and install it; the setup flow starts
   by itself (otherwise Settings → Devices & services → *Add integration* → **Scene Gallery
   Sync**). The only setting is the folder under `www/`; keep the default unless you changed the
   tile's *Picture folder* option.

By hand: copy `custom_components/scene_gallery_sync/` to `<config>/custom_components/`, restart
Home Assistant, then Settings → Devices & services → *Add integration* → **Scene Gallery Sync**.

For a sync without Home Assistant running (a new installation, offline) the plugin's repository
also carries the standalone script `scripts/sync_scene_images.py`, which does the same from a
shell.

`test/test_sync.py` exercises the copy logic against a made-up config directory, with Home
Assistant and Pillow stubbed, so it runs anywhere: `python3 test/test_sync.py`.

## With thanks

This integration only stands on the work of others:
[Tessera](https://github.com/MaxGramser/homeassistant_espscreen) by
[MaxGramser](https://github.com/MaxGramser), and
[Scene Studio](https://github.com/andrejem/scene-studio) by
[andrejem](https://github.com/andrejem). Thank you both.

## License

MIT, see [LICENSE](LICENSE).
