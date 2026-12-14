"""The tunable numbers for ranking and checking matches.

They are kept out of the repository. At startup the server reads, in order:

1. the JSON file named by the MATCHING_SETTINGS_FILE environment variable;
2. backend/matching_settings.local.json (git-ignored);
3. backend/matching_settings.example.json (committed placeholders, so the
   app starts for contributors; a warning is logged).

Every file must have every key in the example file.
"""

import json
import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)

BACKEND = Path(__file__).resolve().parents[1]
LOCAL = BACKEND / "matching_settings.local.json"
EXAMPLE = BACKEND / "matching_settings.example.json"


class SettingsError(RuntimeError):
    pass


def settings_path():
    """(path, is_placeholder) for the file to load."""
    named = os.environ.get("MATCHING_SETTINGS_FILE")
    if named:
        return Path(named), Path(named).resolve() == EXAMPLE.resolve()
    if LOCAL.exists():
        return LOCAL, False
    return EXAMPLE, True


def load(path=None):
    """The settings dict from ``path`` (default: settings_path()). Raises
    SettingsError when the file is missing or lacks a key the example has."""
    placeholder = False
    if path is None:
        path, placeholder = settings_path()
    path = Path(path)
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise SettingsError(f"Cannot read matching settings from {path}: {error}") from error
    expected = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    missing = sorted(key for key in set(expected) - set(settings) if not key.startswith("_"))
    if missing:
        raise SettingsError(f"Matching settings {path} lack: {', '.join(missing)}")
    if placeholder:
        logger.warning("Using placeholder matching settings (%s); rankings are not the real ones", path.name)
    return settings


SETTINGS = load()
