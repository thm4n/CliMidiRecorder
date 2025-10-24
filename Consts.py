"""Session-wide mutable state and constants for the MIDI Sequencer.

All attributes are intentionally simple globals to keep the CLI ergonomic.
In a larger system, consider wrapping these in a dataclass or context object.
"""

from __future__ import annotations

from typing import List, Optional
import mido

# --- Global State and Consts ---

# Data Storage
# List of in-memory recorded MidiFile objects (each represents one take)
recorded_midis: List[mido.MidiFile] = []
# Per-recording time offsets in seconds for alignment during merge
midi_offsets: List[float] = []

# Device State
selected_midi_output_name: Optional[str] = None

# File Consts
TEMP_FILENAME: str = "temp_playback.mid"

# Playback Defaults
# Mode used when play command does not specify mode ('audible' or 'output')
DEFAULT_PLAYBACK_MODE: str = "audible"

# Metronome Settings
# MIDI note used for click (e.g., high woodblock 76, or default 37 side stick)
METRONOME_NOTE: int = 76
# Channel for metronome (often 9 for percussion if GM; leaving 9 by default)
METRONOME_CHANNEL: int = 9
# Velocity pattern (accent first beat) tuple: (accent, normal)
METRONOME_VELOCITIES = (110, 70)
# Beats per bar (for accent logic)
METRONOME_BEATS_PER_BAR: int = 4
