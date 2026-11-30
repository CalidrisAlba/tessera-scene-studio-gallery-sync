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
