from __future__ import annotations

import mido
import os
import pygame
import sys

from Logger import get_logger
logger = get_logger(__name__)

import Consts
import Commands

def setup() -> None:
    """Initialize MIDI (rtmidi backend) and pygame mixer."""
    # MIDI backend
    try:
        mido.set_backend('mido.backends.rtmidi')
        logger.user("Mido backend set to rtmidi.")
    except ImportError:
        logger.critical("rtmidi backend not found. MIDI input/output will not work.")
        raise

    # Pygame mixer (optional for audible playback)
    try:
        pygame.init()
        pygame.mixer.init()
        logger.user("Pygame Mixer initialized for audible playback.")
    except pygame.error as e:
        logger.warning(f"Pygame Mixer initialization failed: {e}. Audible playback may be unavailable.")
        raise

def main() -> None:
    """Entry point launching the command-driven CLI."""
    logger.user("Welcome to the Python MIDI Sequencer CLI (command mode). Type 'help' to begin.")
    Commands.run_cli()

if __name__ == '__main__':
    try:
        setup()
        main()
    finally:
        if pygame.get_init():
            pygame.quit()
        # Remove temp file if present
        if os.path.exists(Consts.TEMP_FILENAME):
            try:
                os.remove(Consts.TEMP_FILENAME)
                logger.debug(f"Removed temporary file: {Consts.TEMP_FILENAME}")
            except OSError as e:
                logger.warning(f"Failed to remove temp file {Consts.TEMP_FILENAME}: {e}")
