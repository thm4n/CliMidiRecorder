# Project Deep Dive: Python MIDI Sequencer CLI

## 1. High-Level Overview
This project is a command-line based MIDI multi-track recording and playback utility. It lets you:
- Select a MIDI input device (e.g., a digital piano) and record performances.
- Maintain multiple recorded takes ("slots") with per-file time offsets for alignment.
- Adjust offsets to synchronize separate performances (e.g., left hand / right hand recorded separately).
- Merge all recorded takes into a single playable in-memory MIDI file.
- Play recordings either audibly (via pygame's MIDI playback facility) or by sending raw MIDI events to an external output device (e.g., piano or synth).
- Save any recording to a `.mid` file.

The workflow: Scan input → Record one or more takes → Optionally adjust offsets → Merge → Playback → Save.

### Core Architectural Principles
- **Global State Container (`Consts.py`)** centralizes transient session data (recorded takes, offsets, selected output port, temp filename). This avoids passing state through many function signatures in this simple CLI context.
- **Separation of Concerns**: Each module owns a coherent responsibility:
  - `Logger.py` – Structured, color-coded logging.
  - `Ports.py` – MIDI device enumeration and availability checks.
  - `Sequencer.py` – Recording logic, merging algorithm, file saving.
  - `Playback.py` – User-facing choice and mechanics of playback (internal vs external).
  - `__main__.py` – Initialization and interactive menu loop; orchestration layer.
- **In-Memory First**: Recordings are kept as `mido.MidiFile` objects in memory until explicitly saved, enabling iterative editing/merging without disk churn.
- **Deterministic Timing**: Timestamps are captured as absolute seconds during recording and later converted to delta ticks when constructing the track, preserving temporal accuracy relative to the chosen tempo.

---
## 2. Module Deep Explanations

### 2.1 `Consts.py`
Holds mutable session-level state:
- `recorded_midis: list[MidiFile]` – Each element represents a separate take. Order matters: indices align with `midi_offsets`.
- `midi_offsets: list[float]` – Time offset (seconds) applied when merging; allows aligning performances recorded at different start times.
- `selected_midi_output_name: str | None` – The currently chosen MIDI output port for playback through external hardware.
- `TEMP_FILENAME: str` – Temporary file used when rendering a `MidiFile` for audible playback via pygame.

Design Rationale:
- Using simple globals keeps the CLI code lean. A more scalable design might wrap this in a `SessionContext` class or dataclass to enable persistence, serialization, or multi-user scenarios.
- Offsets stored separately from `MidiFile` objects avoid mutating track times destructively; the merge process is a pure transformation generating a new composite MIDI.

Potential Improvements:
- Replace lists with a list of dataclasses: `RecordedSlot(mid: MidiFile, offset_seconds: float)`.
- Add validation helpers (e.g., ensuring lengths of `recorded_midis` and `midi_offsets` match).

### 2.2 `Logger.py`
Provides a colorized logging configuration via `ColoredFormatter`.

Key Elements:
- ANSI escape sequences apply color per level (DEBUG grey, INFO green, WARNING yellow, ERROR red, CRITICAL bold red).
- Format includes `[filename:function:lineno]` prefix enhancing traceability during interactive debugging.
- `get_logger(name)` ensures idempotent handler addition (guards via `if not logger.handlers`).

Design Decisions:
- Uses the standard logging library rather than a third-party dependency, keeping footprint minimal.
- Level default is `INFO`; raising to `DEBUG` exposes granular MIDI event reception (helpful for diagnosing timing or filtering issues).

Potential Improvements:
- Add optional file handler for session logs.
- Support environment variable to configure log level dynamically.
- Introduce structured logging (JSON) for later analytics.

### 2.3 `Ports.py`
Handles device discovery and availability checks.

Functions:
- `scan_midi_inputs()` – Lists input names → user selects → returns chosen name. Handles invalid input loops gracefully.
- `scan_midi_outputs()` – Analogous for outputs; stores selection in `Consts.selected_midi_output_name` (side-effect pattern).
- `is_port_available(port_name, is_input=True)` – Attempts to open the port; success implies not hogged by another application (e.g., DAW). Closes immediately.

Design Observations:
- Input/output selection loops use synchronous `input()`, consistent with overall blocking CLI paradigm.
- Device enumeration relies on `mido.get_input_names()` / `get_output_names()`, abstracting backend differences (rtmidi used here).
- Hogged-port detection via `try: open -> except` leverages backend exceptions; this is pragmatic but could differentiate error types (permission, missing device, busy).

Potential Improvements:
- Add caching of last scan results to avoid repeated queries.
- Provide a non-interactive (argument-based) selection path for scripting.
- Surface detailed exception types (e.g., differentiate OS-level errors from usage conflicts).

### 2.4 `Playback.py`
Manages playback mode selection and execution.

Functions:
- `choose_and_play(midifile)` – Interactive choice between audible (pygame) and external MIDI output. Performs lazy output device selection if not already chosen.
- `play_midi_file_via_output(midifile, port_name)` – Streams `midifile.play()` events to output port. Sends an "All Notes Off" (CC 123) at end to prevent stuck notes.
- `play_midi_file_via_pygame(midifile)` – Persists to temp file, uses `pygame.mixer.music` to load and play; polls for user ENTER to stop early.

Timing & Control:
- For external playback, iteration uses `midifile.play()` which internally yields messages spaced by computed `time` fields. This simplifies manual sleep handling.
- Early termination uses `input()` check every message; this blocks until user presses enter—may slightly distort timing if the console waits. A more advanced solution would run playback in a separate thread with non-blocking key detection.

Resource Handling:
- Temp file deleted in `finally` block to avoid residue even on failures.
- Pygame initialization is checked defensively (`pygame.get_init()` and `pygame.mixer.get_init()`).

Potential Improvements:
- Replace ENTER-based stop with signal or keyboard listener for non-blocking interaction.
- Support looped playback or seeking.
- Add velocity scaling or channel filtering on-the-fly.

### 2.5 `Sequencer.py`
Core recording, transformation, and merging logic.

Functions:
- `save_midi_file(midifile)` – Validates filename, enforces `.mid` extension.
- `record_midi(input_port_name)` – Polls the port using `receive(block=False)` capturing events with absolute timestamps; converts to delta ticks post-capture.
- `merge_and_play_all()` – Merges all recorded takes adjusting for per-slot offsets, then invokes playback chooser.

Recording Workflow:
1. User initiates recording → ensures port availability via `is_port_available()`.
2. Creates new `MidiFile` with a single `MidiTrack` and initial tempo meta message.
3. Poll loop: non-blocking receive; filters out meta/system messages (sysex, clock, active sensing) to keep musical content focused.
4. Each accepted message stored as `(abs_time_seconds, msg)`.
5. Upon Ctrl+C, sorts messages, converts absolute times to delta ticks using `mido.second2tick()` with a fixed tempo (120 BPM).

Delta Conversion Mechanics:
- Maintains `last_abs_time`; delta = current - last.
- `mido.second2tick(delta, ticks_per_beat, tempo)` maps real seconds to MIDI tick resolution.
- Fixed tempo assumption simplifies conversion; variable tempo support would require capturing tempo changes and mapping against cumulative microseconds.

Merging Algorithm Details:
1. Initialize master file (`ticks_per_beat=480` for moderate resolution) and tempo meta.
2. For each recorded file and its offset:
   - Convert offset seconds to ticks (using common tempo).
   - Walk through each track accumulating `current_tick_time` (sum of delta times) to derive absolute tick time for each event.
   - Ignore tempo meta messages inside individual takes to avoid duplicates.
   - Store events as `(abs_time_with_offset_ticks, cloned_msg_with_zero_time)`.
3. Sort all events by absolute tick time.
4. Reconstruct master track computing delta ticks between successive absolute times.

Why Zero-Time Clones?
- Setting `time=0` on collected events ensures that when reassembling we control delta calculation precisely based on sorted absolute times rather than inheriting recorded deltas twice.

Edge Cases Considered:
- Empty recording list aborts early.
- If merged track ends up only with tempo message, playback is skipped.
- Offsets can be negative (handled naturally; could result in earliest events having negative times if not guarded—currently offset conversion simply adds; negative offsets work as earlier absolute times and produce correct deltas after sorting).

Potential Improvements:
- Support multiple tracks per recording (currently additional tracks are iterated, but recording only creates one).
- Allow per-track tempo changes or different BPM assumptions.
- Add quantization option (snap events to nearest tick subdivision).
- Add swing/humanization adjustments.

### 2.6 `__main__.py`
Entry point and primary user interface loop.

Key Components:
- `setup()` – Sets Mido backend (`rtmidi`), initializes pygame (critical for audible playback), raises on failure for reliability.
- `main_menu()` – Interactive loop rendering options and routing user choices to respective module functions.
- Direct invocation block (`if __name__ == '__main__':`) duplicates some initialization logic then calls `setup()` and `main_menu()`, followed by cleanup.

Flow Control:
- Maintains a local `input_port_name` variable rather than storing in globals; output port selection persists via `Consts.selected_midi_output_name`.
- After recording a new file, a post-record menu allows immediate playback and/or saving.
- Cleanup ensures pygame quits and temp file removed, avoiding resource leakage.

Potential Improvements:
- Refactor duplicated initialization between `setup()` and bottom block.
- Introduce argument parsing (e.g., `--headless`, `--auto-play`, `--bpm 90`).
- Add persistence layer (save session state with offsets and list of recordings).

---
## 3. Data Flow & Lifecycle

### Recording Lifecycle
Input selection → User triggers recording → Messages captured with absolute timestamps → Conversion to delta ticks → Stored as in-memory `MidiFile` in `Consts.recorded_midis` with corresponding offset 0.0.

### Offset Adjustment
User modifies `midi_offsets[i]` for alignment. These offsets do NOT mutate the underlying `MidiFile`; they apply only during merging.

### Merging & Playback
`merge_and_play_all()` composes a master track computing absolute tick positions per event across all takes factoring offsets → reconstituted deltas → user selects playback method.

### Saving
Any `MidiFile` (usually last recorded or merged if extended) can be persisted using `save_midi_file()`.

---
## 4. Timing Model Explained
- Absolute Wall Clock Capture: `time.time()` differences reflect human performance timing under fixed tempo assumption.
- Conversion: `second2tick()` maps real seconds to ticks based on `ticks_per_beat` (480) and tempo (120 BPM → 500,000 microseconds per beat).
- Limitation: Changing tempo mid-performance is unsupported; all takes assumed same BPM.

### Accuracy Considerations
- Polling with `receive(block=False)` and a `sleep(0.001)` introduces up to 1ms jitter—acceptable for human performance; could be improved using blocking receive with timestamp capture on arrival if backend supports it.

---
## 5. Error Handling & Logging Strategy
- Logging levels highlight normal vs exceptional events (Warnings for user missteps, Errors for failures, Critical for initialization problems).
- Try/Except blocks wrap device scanning, port opening, playback operations, file saving to prevent crashes and guide corrective action.
- KeyboardInterrupt used intentionally to end recording gracefully.

Potential Enhancements:
- Differentiate recoverable vs fatal errors structurally.
- Add retry logic for transient port failures.

---
## 6. Extensibility Roadmap
1. Session Persistence: Save JSON manifest referencing recorded `.mid` files and their offsets.
2. Multi-Track Recording: Allow simultaneous input from multiple ports (threaded capture).
3. Non-Blocking Playback UI: Use threads or asyncio + `prompt_toolkit` for richer controls (pause, seek, loop).
4. Tempo Mapping: Allow user-defined BPM per recording or detect tempo via tapping.
5. Effects Layer: Real-time transposition, velocity scaling, channel remap.
6. Quantization & Editing: Provide CLI commands to quantize to nearest subdivision, delete notes, or shift ranges.
7. Export Formats: Convert to MusicXML or simple text representation for analysis.
8. Testing Suite: Add unit tests for merging logic and offset math.

---
## 7. Potential Refactors
- Introduce `SessionContext` class encapsulating recorded slots and operations; reduce reliance on globals.
- Replace interactive `input()` loops with command dispatcher parsing typed commands (e.g., `record`, `play 2`, `offset 1 -0.25`).
- Abstract backend differences (pygame vs external MIDI) behind a `PlaybackStrategy` interface.

---
## 8. Common Edge Cases & Current Handling
| Scenario | Current Behavior | Improvement Idea |
|----------|------------------|------------------|
| No devices found | Logs error, returns None | Offer retry or guidance to install drivers |
| User enters invalid menu choice | Warning & loop | Accept partial matches (e.g., 'rec' → record) |
| Pygame init fails | Audible playback disabled | Provide fallback using fluidSynth if available |
| Negative offset pushes earliest event before 0 | Produces positive delta from 0 (works) | Enforce non-negative master start or pad with initial silence meta events |
| External playback early stop | Blocks on input per event | Use async keyboard listener to avoid timing distortion |
| Saving to unwritable path | Exception caught, asks again | Pre-validate path & permissions |

---
## 9. Security & Resource Considerations
- No external network I/O; minimal security surface.
- File operations limited to temp file and user-specified save path.
- Potential risk: Very large recordings may consume memory; consider streaming or incremental writing for very long sessions.

---
## 10. Glossary
- **MIDI**: Protocol for musical instrument digital interface events (note_on, note_off, control_change, etc.).
- **Ticks Per Beat**: Resolution of timing within a beat; higher values allow finer temporal precision.
- **Tempo Meta Message**: MIDI message specifying microseconds per beat affecting tick-to-time conversion.
- **Offset**: Time shift applied to a track/take during merging to align notes rhythmically.
- **Hogged Port**: A device currently opened exclusively by another application.

---
## 11. Suggested Next Steps (Quick Wins)
- Add a `requirements.txt` enumerating dependencies (`mido`, `python-rtmidi`, `pygame`).
- Create a simple test for merging correctness (ensure monotonic delta construction and note count preservation).
- Add command to list merged event times without playback for verification.

---
## 12. Final Thoughts
This codebase provides a clean, approachable foundation for iterative MIDI capture and layering. The merging algorithm and timing conversion logic are the heart of musical correctness; future enhancements should preserve their clarity while expanding interactivity and flexibility.

Feel free to expand this document as the project evolves.
