# -*- coding: utf-8 -*-
"""Shared constants for the soundboard application modules."""

RATE = 48000
CHANNELS = 2
BLOCK = 1024
AUDIO_EXT = (".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac", ".wma", ".opus")
MAX_FILES_PER_IMPORT = 200
DEFAULT_STOP_HOTKEY = "ctrl+alt+s"

# Mouse-like hotkey tokens use Raw Input; wheel tokens are pulse events.
RAW_MOUSE_TOKENS = {"mouse3", "mouse4", "mouse5",
                    "wheelup", "wheeldown", "wheelleft", "wheelright"}
RAW_PULSE_TTL = 0.12
