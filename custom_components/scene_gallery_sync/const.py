"""Constants of Scene Gallery Sync."""

from __future__ import annotations

import re

DOMAIN = "scene_gallery_sync"

# The folder under www/ the pictures go to: the tile's "Picture folder" option.
DEFAULT_FOLDER = "scene-gallery"

# One path segment, nothing else: it becomes a directory under www/.
FOLDER_OK = re.compile(r"^[A-Za-z0-9._-]+$")

# The unique id of a scene's picture entity: one per scene entity, kept across restarts.
PICTURE_PREFIX = f"{DOMAIN}_picture_"

# The unique id prefix of Scene Studio's own scene entities ("saved_scene_<scene id>"), the bridge
# between a scene in Scene Studio's storage and its entity in the registry.
SCENE_PREFIX = "saved_scene_"

# The unique id of a scene's "lights off" entity: one per saved scene, kept across restarts.
OFF_PREFIX = f"{DOMAIN}_off_"

# The unique id of the single "off" key that forwards to the off entity of the scene that ran last.
ALIAS_UNIQUE_ID = f"{DOMAIN}_off_alias"

# What the off entities are called: per scene "<scene name> <off name>", the key itself just that.
DEFAULT_OFF_NAME = "Off"

# Scene Studio's domain and the service that ends every dynamic and music scene on given lights.
STUDIO_DOMAIN = "scene_studio"
STUDIO_STOP = "stop_dynamic_scenes_for_targets"
