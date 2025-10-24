from __future__ import annotations

import mido
import time
import os
import pygame
from typing import Optional

from Logger import get_logger
logger = get_logger(__name__)

import Consts
from Ports import scan_midi_outputs 

# The main Sequencer logic calls this to start Playback
def choose_and_play(midifile: mido.MidiFile, mode: Optional[str] = None) -> None:
    """Play a MidiFile using specified mode or default from Consts.DEFAULT_PLAYBACK_MODE.

    mode: 'audible' | 'output' | None -> None means use default (no prompt).
    """
    effective_mode = (mode or Consts.DEFAULT_PLAYBACK_MODE).lower()
    if effective_mode in ('audible', 'a'):
        if not pygame.get_init() or not pygame.mixer.get_init():
            logger.warning("Audible playback unavailable (pygame not initialized).")
            return
        logger.user("Initiating Audible Playback.")
        play_midi_file_via_pygame(midifile)
        return
    if effective_mode in ('output', 'o'):
        if not Consts.selected_midi_output_name:
            scan_midi_outputs()
            if not Consts.selected_midi_output_name:
                logger.warning("Output playback cancelled; no device selected.")
                return
        logger.user("Initiating MIDI Output Playback.")
        play_midi_file_via_output(midifile, Consts.selected_midi_output_name)
        return
    logger.warning(f"Unknown playback mode '{effective_mode}'. Set Consts.DEFAULT_PLAYBACK_MODE or provide a valid mode.")

def play_midi_file_via_output(midifile: mido.MidiFile, port_name: str) -> None:
    """Plays a mido.MidiFile object by sending messages to a selected MIDI output port."""
    logger.user(f"\n--- Playing Back via MIDI Output: {port_name} ---")
    logger.user("Press Ctrl+C to stop playback early.")
    try:
        with mido.open_output(port_name) as port:
            try:
                for msg in midifile.play():
                    port.send(msg)
            except KeyboardInterrupt:
                logger.user("Playback interrupted by user (^C). Sending All Notes Off.")
            # Ensure all notes off (CC 123) per MIDI spec
            try:
                port.send(mido.Message('control_change', control=123, value=0))
            except Exception as e:
                logger.debug(f"Failed to send All Notes Off: {e}")
            logger.user("Playback finished.")
    except Exception as e:
        logger.error(f"An error occurred during MIDI output playback: {e}")

def play_midi_file_via_pygame(midifile: mido.MidiFile) -> None:
    """Saves the mido.MidiFile object to a temp file and plays it using pygame."""
    if not pygame.get_init() or not pygame.mixer.get_init():
        logger.warning("Pygame Mixer not initialized. Cannot play audibly.")
        return

    logger.user("\n--- Playing Back MIDI (Audible Playback) ---")
    
    try:
        midifile.save(Consts.TEMP_FILENAME)
        pygame.mixer.music.load(Consts.TEMP_FILENAME)
        pygame.mixer.music.play()

        logger.user("Playing... Press [ENTER] to stop Playback.")

        while pygame.mixer.music.get_busy():
            if input() == '': 
                pygame.mixer.music.stop()
                logger.user("Stopping Playback prematurely.")
                break
            time.sleep(0.1) 
            
        pygame.mixer.music.stop()
        logger.user("Playback finished.")
            
    except pygame.error as e:
        logger.error(f"Pygame Playback error: {e}. Check soundfont/configuration.")
    except Exception as e:
        logger.error(f"An unexpected error occurred during pygame Playback: {e}")
    finally:
        if os.path.exists(Consts.TEMP_FILENAME):
            os.remove(Consts.TEMP_FILENAME)
            logger.debug(f"Removed temporary file: {Consts.TEMP_FILENAME}")
