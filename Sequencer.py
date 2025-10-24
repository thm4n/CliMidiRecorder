from __future__ import annotations

import time
import mido
from mido import MidiFile, MidiTrack
from typing import List, Optional, Tuple

from Logger import get_logger
logger = get_logger(__name__)

import Consts
from Ports import is_port_available
from Playback import choose_and_play # needed for merging and playing

def save_midi_file(midifile: MidiFile) -> None:
    """Saves a mido.MidiFile object to a file."""
    while True:
        filename = input("Enter a filename to save (e.g., 'recording.mid'): ")
        if not filename.lower().endswith(('.mid', '.midi')):
            filename += '.mid'
            
        try:
            midifile.save(filename)
            logger.user(f"File saved successfully as: {filename}")
            break
        except Exception as e:
            logger.error(f"Error saving file '{filename}': {e}. Please try a different filename.")

def record_midi(input_port_name: str, metronome: bool = False, play_along: bool = False, bpm: int = 120, metronome_bpm: Optional[float] = None) -> Optional[MidiFile]:
    """Records MIDI messages from the selected port until the user stops.

    metronome: if True and an output device is selected, sends click notes each beat.
    play_along: if True and output selected, streams merged existing tracks while recording.
    bpm: default tempo if metronome_bpm not provided.
    metronome_bpm: overrides bpm for click timing (beats per minute).
    """
    logger.user("\n--- Starting MIDI Recording ---")
    logger.user(f"Listening on device: {input_port_name}")
    input("Press [ENTER] to start recording...")
    
    # Check for Hogged Port
    if not is_port_available(input_port_name, is_input=True):
        logger.error(f"Cannot start recording: MIDI input '{input_port_name}' is currently hogged. Please close the other program (e.g., DAW) and try again.")
        return None
    
    mid = MidiFile(ticks_per_beat=480)
    track = MidiTrack()
    mid.tracks.append(track)
    tempo_us = mido.bpm2tempo(bpm)
    track.append(mido.MetaMessage('set_tempo', tempo=tempo_us))
    
    recorded_messages: List[Tuple[float, mido.Message]] = []
    start_time: float = time.time()
    
    # Metronome setup
    next_click_time: float = 0.0
    effective_bpm = metronome_bpm if (metronome_bpm and metronome_bpm > 0) else bpm
    seconds_per_beat: float = 60.0 / effective_bpm
    beat_index: int = 0
    have_output = (metronome or play_along) and Consts.selected_midi_output_name is not None
    # Pre-merge existing tracks for play-along (excluding the new one being recorded)
    merged_events: List[Tuple[float, mido.Message]] = []
    if play_along and Consts.recorded_midis:
        tempo_us_existing = mido.bpm2tempo(120)
        for i, existing_mid in enumerate(Consts.recorded_midis):
            offset_seconds = Consts.midi_offsets[i]
            offset_ticks = mido.second2tick(offset_seconds, existing_mid.ticks_per_beat, tempo_us_existing)
            for tr in existing_mid.tracks:
                current_ticks = 0
                for msg in tr:
                    if msg.is_meta and msg.type == 'set_tempo':
                        continue
                    current_ticks += msg.time
                    abs_ticks = current_ticks + offset_ticks
                    # Convert ticks back to seconds for scheduling using same tempo
                    abs_seconds = mido.tick2second(abs_ticks, existing_mid.ticks_per_beat, tempo_us_existing)
                    merged_events.append((abs_seconds, msg.copy(time=0)))
        merged_events.sort(key=lambda x: x[0])
        logger.debug(f"Play-along prepared with {len(merged_events)} events.")
    play_along_index = 0

    try:
        with mido.open_input(input_port_name) as port:
            out_port = None
            if have_output:
                try:
                    out_port = mido.open_output(Consts.selected_midi_output_name)
                    if metronome:
                        logger.user(f"Metronome active on output: {Consts.selected_midi_output_name}")
                    if play_along and merged_events:
                        logger.user(f"Play-along streaming {len(merged_events)} existing events.")
                except Exception as e:
                    logger.warning(f"Output features disabled (cannot open output): {e}")
                    have_output = False

            logger.user("🔴 Recording... Press Ctrl+C to stop and process.")

            while True:
                now = time.time()
                # Handle incoming messages
                msg = port.receive(block=False)
                if msg is not None:
                    if not msg.is_meta and msg.type not in ('sysex', 'clock', 'active_sensing'):
                        abs_time = now - start_time
                        recorded_messages.append((abs_time, msg))
                        logger.debug(f"Received message: {msg} at {abs_time:.4f}s")

                # Metronome tick
                if have_output and now - start_time >= next_click_time:
                    accent = (beat_index % Consts.METRONOME_BEATS_PER_BAR) == 0
                    velocity = Consts.METRONOME_VELOCITIES[0] if accent else Consts.METRONOME_VELOCITIES[1]
                    try:
                        if out_port:
                            out_port.send(mido.Message('note_on', note=Consts.METRONOME_NOTE, velocity=velocity, channel=Consts.METRONOME_CHANNEL))
                            # Short note_off after 50ms
                            out_port.send(mido.Message('note_off', note=Consts.METRONOME_NOTE, velocity=0, channel=Consts.METRONOME_CHANNEL))
                    except Exception as e:
                        logger.debug(f"Metronome send failed: {e}")
                    beat_index += 1
                    next_click_time += seconds_per_beat

                # Play-along event streaming
                if have_output and play_along and merged_events:
                    rel_time = now - start_time
                    # Send all events whose scheduled time <= rel_time
                    while play_along_index < len(merged_events) and merged_events[play_along_index][0] <= rel_time:
                        _, msg_to_send = merged_events[play_along_index]
                        try:
                            out_port.send(msg_to_send)
                        except Exception as e:
                            logger.debug(f"Play-along send failed: {e}")
                        play_along_index += 1
                    if play_along_index >= len(merged_events) and play_along:
                        # Once all sent, disable further processing
                        play_along = False

                # Sleep a little to reduce CPU usage
                time.sleep(0.001)

    except KeyboardInterrupt:
        logger.user("\n🛑 Recording stopped by user (Ctrl+C). Processing data...")
        pass 
    except Exception as e:
        logger.error(f"An unexpected error occurred during recording: {e}")
        return None
    finally:
        # Ensure metronome output port closed
        try:
            if 'out_port' in locals() and out_port:
                out_port.close()
        except Exception:
            pass

    if not recorded_messages:
        logger.warning("Recording stopped, but no MIDI messages were recorded.")
        return None
        
    logger.user("Processing recorded messages...")
    recorded_messages.sort(key=lambda x: x[0])
    
    last_abs_time = 0
    tempo = tempo_us 
    
    for abs_time, msg in recorded_messages:
        delta_time_s = abs_time - last_abs_time
        
        delta_time_ticks = mido.second2tick(delta_time_s, mid.ticks_per_beat, tempo)
        new_msg = msg.copy(time=delta_time_ticks)
        track.append(new_msg)
        last_abs_time = abs_time
        
    logger.user(f"Recording complete. {len(track) - 1} events recorded.")
    return mid

def merge_and_play_all() -> None:
    """Merges all recorded MIDI files with their offsets and plays the result."""
    if not Consts.recorded_midis:
        logger.warning("No MIDI files have been recorded yet to merge.")
        return

    logger.user("\n--- Merging All Recordings ---")
    
    master_mid = MidiFile(ticks_per_beat=480)
    master_track = MidiTrack()
    master_mid.tracks.append(master_track)
    tempo_us = mido.bpm2tempo(120)
    master_track.append(mido.MetaMessage('set_tempo', tempo=tempo_us))
    all_events = []
    
    for i, mid in enumerate(Consts.recorded_midis):
        offset_seconds = Consts.midi_offsets[i]
        offset_ticks = mido.second2tick(offset_seconds, mid.ticks_per_beat, tempo_us)
        
        logger.debug(f"Processing slot {i} with offset {offset_seconds:.2f}s ({offset_ticks} ticks).")
        
        for track in mid.tracks:
            current_tick_time = 0
            for msg in track:
                if msg.is_meta and msg.type == 'set_tempo':
                    continue 

                current_tick_time += msg.time
                abs_time_ticks = current_tick_time + offset_ticks
                all_events.append((abs_time_ticks, msg.copy(time=0))) 
                logger.debug(f"Event added: Type={msg.type}, AbsTicks={abs_time_ticks}")
    
    all_events.sort(key=lambda x: x[0])
    
    last_abs_time = 0
    for abs_time_ticks, msg in all_events:
        delta_time_ticks = abs_time_ticks - last_abs_time
        master_track.append(msg.copy(time=delta_time_ticks))
        last_abs_time = abs_time_ticks
        
    logger.user(f"Merged successfully. Total events in master track: {len(master_track)}")
    
    if len(master_track) > 1:
        choose_and_play(master_mid)
    else:
        logger.warning("The merged file is empty (only contains tempo message).")
