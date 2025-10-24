from __future__ import annotations

import mido
import sys
from typing import List, Optional

from Logger import get_logger
logger = get_logger(__name__)

import Consts

def scan_midi_inputs(index: Optional[int] = None) -> Optional[str]:
    """List MIDI input devices and optionally select by index.

    If index is provided and valid, returns that device immediately.
    If only one device exists, auto-selects it.
    Returns chosen device name or None.
    """
    logger.user("--- MIDI Input Devices ---")
    try:
        inputs = mido.get_input_names()
        if not inputs:
            logger.warning("No MIDI input devices found.")
            return None
        for i, name in enumerate(inputs):
            logger.user(f"  [{i}] {name}")
        # Auto-select logic
        if index is not None:
            if 0 <= index < len(inputs):
                logger.user(f"Selected Input: {inputs[index]}")
                return inputs[index]
            logger.warning("Input index out of range; no selection made.")
            return None
        if len(inputs) == 1:
            logger.user(f"Auto-selected sole Input device: {inputs[0]}")
            return inputs[0]
        return None
    except Exception as e:
        logger.error(f"Input scan error: {e}")
        return None

def scan_midi_outputs(index: Optional[int] = None) -> Optional[str]:
    """List MIDI output devices and optionally select by index.

    Sets Consts.selected_midi_output_name when selection succeeds.
    Returns selected output name or None.
    """
    logger.user("--- MIDI Output Devices ---")
    try:
        outputs = mido.get_output_names()
        if not outputs:
            logger.warning("No MIDI output devices found.")
            return None
        for i, name in enumerate(outputs):
            logger.user(f"  [{i}] {name}")
        if index is not None:
            if 0 <= index < len(outputs):
                Consts.selected_midi_output_name = outputs[index]
                logger.user(f"Selected Output: {Consts.selected_midi_output_name}")
                return Consts.selected_midi_output_name
            logger.warning("Output index out of range; no selection made.")
            return None
        if len(outputs) == 1:
            Consts.selected_midi_output_name = outputs[0]
            logger.user(f"Auto-selected sole Output device: {Consts.selected_midi_output_name}")
            return Consts.selected_midi_output_name
        return None
    except Exception as e:
        logger.error(f"Output scan error: {e}")
        return None

def is_port_available(port_name: str, is_input: bool = True) -> bool:
    """
    Checks if a MIDI port can be opened, indicating it's not hogged by another process.
    Returns True if available, False otherwise.
    """
    port = None
    try:
        if is_input:
            # Attempt to open the input port without extra arguments to avoid Windows MM API error
            port = mido.open_input(port_name)
        else:
            # Attempt to open the output port
            port = mido.open_output(port_name)
        
        logger.debug(f"Port check successful for: {port_name}. Closing port.")
        return True
    except Exception as e:
        # rtmidi typically raises an exception if the device is already in use (hogged)
        logger.error(f"Port '{port_name}' appears to be hogged by another application: {e}")
        return False
    finally:
        if port:
            port.close()
