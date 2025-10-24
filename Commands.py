"""Command-driven interface replacing numeric menu selection.

Supports history navigation (up/down) via readline and command parsing with arguments.
"""
from __future__ import annotations

import shlex
import readline  # Provides line editing & history on POSIX
from typing import Callable, Dict, List, Optional
import difflib

import Consts
import Ports
import Sequencer
import Playback
from Logger import get_logger

logger = get_logger(__name__)

# Maintain an input port selection locally (not stored globally like output)
_input_port_name: Optional[str] = None

CommandFunc = Callable[[List[str]], None]

def _err(message: str, hint: Optional[str] = None) -> None:
    """Standardized error output with optional hint."""
    if hint:
        logger.error(f"{message} | Hint: {hint}")
    else:
        logger.error(message)

class CommandRegistry:
    def __init__(self) -> None:
        self._commands: Dict[str, CommandFunc] = {}
        self._help: Dict[str, str] = {}

    def register(self, name: str, func: CommandFunc, help_text: str) -> None:
        self._commands[name] = func
        self._help[name] = help_text

    def execute(self, line: str) -> None:
        line = line.strip()
        if not line:
            return
        try:
            parts = shlex.split(line)
        except ValueError as e:
            logger.error(f"Parse error: {e}")
            return
        cmd = parts[0].lower()
        args = parts[1:]
        if cmd in ("help", "?"):
            self.show_help(args)
            return
        func = self._commands.get(cmd)
        if not func:
            suggestion = difflib.get_close_matches(cmd, self._commands.keys(), n=1)
            if suggestion:
                _err(f"Unknown command: {cmd}", f"Did you mean '{suggestion[0]}'?")
            else:
                _err(f"Unknown command: {cmd}", "Type 'help' to list commands.")
            return
        try:
            func(args)
        except Exception as e:
            logger.error(f"Error executing command '{cmd}': {e}")

    def show_help(self, args: List[str]) -> None:
        if args:
            for a in args:
                h = self._help.get(a)
                if h:
                    logger.user(f"{a}: {h}")
                else:
                    _err(f"No help for command: {a}")
            return
        logger.user("Available commands (type 'help <command>' for details):")
        for name in sorted(self._commands.keys()):
            logger.user(f"  {name:<12} {self._help.get(name,'')}")
        logger.user("Examples: 'record --play', 'offset set 0 1.25', 'play 2'")

registry = CommandRegistry()

# --- Readline Completion Setup ---

_ARG_HINTS = {
    'scan': ['input', 'output'],
    'offset': ['list', 'set'],
    'playmode': ['audible', 'output'],
    'play': ['audible', 'output'],
    'remove': [],
    'import': [],
    'playout': [],
}

def _list_indices() -> List[str]:
    return [str(i) for i in range(len(Consts.recorded_midis))]

def _completer(text: str, state: int) -> Optional[str]:
    """Readline completer providing command & argument suggestions.

    Rules:
    - First token: command names.
    - Second token: context-specific (e.g., scan -> input/output, offset -> list/set, play -> indices/modes).
    - For 'offset set' third token -> indices; fourth token -> placeholder suggestion '<seconds>'.
    - For commands needing index (play, rerecord, save, offset set) offer indices.
    - Modes audible/output completion.
    """
    buffer = readline.get_line_buffer()
    line = buffer.lstrip()
    start_index = len(buffer) - len(text)

    parts = shlex.split(line) if line else []
    # If cursor after a space, allow adding new token
    if buffer.endswith(' '):
        parts.append('')

    # No tokens yet: complete command names
    if len(parts) <= 1:
        options = [c for c in registry._commands.keys() if c.startswith(text)]
    else:
        cmd = parts[0]
        token_index = len(parts) - 1  # 0-based position of current token
        current = parts[-1]
        options: List[str] = []
        # Command-specific logic
        if cmd == 'scan' and token_index == 1:
            options = [o for o in _ARG_HINTS['scan'] if o.startswith(current)]
        elif cmd == 'offset':
            if token_index == 1:
                options = [o for o in _ARG_HINTS['offset'] if o.startswith(current)]
            elif token_index == 2 and parts[1] == 'set':
                options = [i for i in _list_indices() if i.startswith(current)]
            elif token_index == 3 and parts[1] == 'set':
                # Suggest placeholder seconds values
                seconds_samples = ['0', '0.25', '0.5', '1.0', '1.25', '2.0']
                options = [s for s in seconds_samples if s.startswith(current)]
        elif cmd == 'play':
            if token_index == 1:
                # Could be index or mode
                options = [i for i in _list_indices() if i.startswith(current)] + [m for m in _ARG_HINTS['play'] if m.startswith(current)]
            elif token_index == 2:
                # Mode suggestions if index given first
                options = [m for m in _ARG_HINTS['play'] if m.startswith(current)]
        elif cmd == 'rerecord' and token_index == 1:
            options = [i for i in _list_indices() if i.startswith(current)]
        elif cmd == 'save' and token_index == 1:
            options = [i for i in _list_indices() if i.startswith(current)]
        elif cmd == 'playmode' and token_index == 1:
            options = [o for o in _ARG_HINTS['playmode'] if o.startswith(current)]
        elif cmd == 'remove' and token_index == 1:
            options = [i for i in _list_indices() if i.startswith(current)]
        elif cmd == 'import' and token_index == 1:
            # Suggest files/dirs in CWD matching prefix
            import os
            try:
                entries = os.listdir('.')
                midi_entries = [e for e in entries if e.lower().endswith(('.mid', '.midi')) or os.path.isdir(e)]
                options = [e for e in midi_entries if e.startswith(current)]
            except Exception:
                options = []
        elif cmd == 'playout' and token_index == 1:
            options = [i for i in _list_indices() if i.startswith(current)]
        elif cmd == 'record':
            # Offer flags after initial token
            flag_candidates = ['--play', '--save', '--click', '--along']
            # Avoid suggesting flags already used
            used = set(parts[1:])
            options = [f for f in flag_candidates if f.startswith(current) and f not in used]
        else:
            # Fallback: no options
            options = []

    options = sorted(options)
    if state < len(options):
        return options[state]
    return None

def setup_readline() -> None:
    try:
        readline.set_completer_delims(' \t\n')  # Keep things simple
        readline.parse_and_bind('tab: complete')
        readline.set_completer(_completer)
    except Exception as e:
        logger.debug(f"Readline setup failed: {e}")

# --- Command Implementations ---

def cmd_scan(args: List[str]) -> None:
    """Usage: scan input [index] | scan output [index]

    If index provided selects that device; if none and single device exists auto-selects.
    """
    if not args:
        logger.user("Usage: scan <input|output> [index]")
        return
    target = args[0].lower()
    index: Optional[int] = None
    if len(args) > 1:
        if args[1].isdigit():
            index = int(args[1])
        else:
            _err("Index must be a number.")
            return
    if target == 'input':
        global _input_port_name
        _input_port_name = Ports.scan_midi_inputs(index=index)
    elif target == 'output':
        Ports.scan_midi_outputs(index=index)
    else:
        _err("Unknown scan target.", "Use 'scan input' or 'scan output'.")

def cmd_record(args: List[str]) -> None:
    if not _input_port_name:
        _err("No input selected.", "Run 'scan input' first.")
        return
    use_click: bool = False
    metronome_bpm: Optional[float] = None
    i = 0
    while i < len(args):
        tok = args[i]
        if tok.startswith('--click'):
            use_click = True
            # Forms: --click | --click=120 | --click 120
            if tok.startswith('--click='):
                val = tok.split('=',1)[1]
                if val:
                    try:
                        metronome_bpm = float(val)
                    except ValueError:
                        _err("Invalid --click BPM.", "Use --click=120 or --click 120")
                        return
            else:
                # Check next arg for numeric BPM
                if i + 1 < len(args):
                    nxt = args[i+1]
                    try:
                        metronome_bpm = float(nxt)
                        # Consume next token so it's not treated as another flag
                        i += 1
                    except ValueError:
                        pass  # plain --click without BPM -> default
        i += 1
    use_along = '--along' in args
    # Auto-select output if metronome requested and none chosen
    if use_click and not Consts.selected_midi_output_name:
        Ports.scan_midi_outputs()
        if not Consts.selected_midi_output_name:
            logger.warning("Metronome requested but no MIDI output device selected.")
    mid = Sequencer.record_midi(
        _input_port_name,
        metronome=use_click,
        play_along=use_along,
        metronome_bpm=metronome_bpm
    )
    if not mid:
        return
    Consts.recorded_midis.append(mid)
    Consts.midi_offsets.append(0.0)
    # Auto play & save prompt mimic previous flow (now via flags)
    auto_play = '--play' in args
    auto_save = '--save' in args
    if auto_play:
        Playback.choose_and_play(mid)
    if auto_save:
        Sequencer.save_midi_file(mid)

def cmd_status(args: List[str]) -> None:
    if not Consts.recorded_midis:
        logger.info("No recordings yet. Use 'record' to create one.")
        return
    for i, mid in enumerate(Consts.recorded_midis):
        num_events = sum(len(t) for t in mid.tracks)
        logger.user(f"[{i}] events={num_events} offset={Consts.midi_offsets[i]:.2f}s")


def cmd_offset(args: List[str]) -> None:
    """Usage: offset list | offset set <index> <seconds>"""
    if not args:
        logger.info("Usage: offset list | offset set <index> <seconds>")
        return
    action = args[0]
    if action == 'list':
        cmd_status([])
        return
    if action == 'set':
        if len(args) < 3:
            _err("offset set requires 2 arguments.", "Usage: offset set <index> <seconds>")
            return
        try:
            idx = int(args[1])
            val = float(args[2])
        except ValueError:
            _err("Invalid number for index/seconds.")
            return
        if not (0 <= idx < len(Consts.recorded_midis)):
            _err("Index out of range.")
            return
        Consts.midi_offsets[idx] = val
        logger.info(f"Offset for slot {idx} set to {val:.2f}s (auto-merging & playing)")
        # Immediately merge & play so user hears timing change
        Sequencer.merge_and_play_all()
        return
    _err("Unknown offset action.", "Use 'offset list' or 'offset set'.")


def cmd_merge(args: List[str]) -> None:
    Sequencer.merge_and_play_all()


def cmd_save(args: List[str]) -> None:
    if not Consts.recorded_midis:
        _err("Nothing to save.", "Record first with 'record'.")
        return
    if args and args[0].isdigit():
        idx = int(args[0])
        if not (0 <= idx < len(Consts.recorded_midis)):
            _err("Index out of range.")
            return
        Sequencer.save_midi_file(Consts.recorded_midis[idx])
    else:
        Sequencer.save_midi_file(Consts.recorded_midis[-1])


def cmd_play(args: List[str]) -> None:
    """Usage: play [slot] [audible|output]

    Examples:
      play                -> plays last recording (interactive mode select)
      play 0 audible      -> plays slot 0 audibly
      play output         -> plays last via selected output (or scans)
    """
    if not Consts.recorded_midis:
        _err("No recordings to play.", "Record one using 'record'.")
        return
    slot: Optional[int] = None
    mode: Optional[str] = None
    for token in args:
        t = token.lower()
        if t.isdigit() and slot is None:
            slot = int(t)
        elif t in ('audible', 'output', 'a', 'o') and mode is None:
            mode = t
        else:
            _err(f"Unrecognized play argument: {token}")
            return
    mid = Consts.recorded_midis[slot] if slot is not None else Consts.recorded_midis[-1]
    Playback.choose_and_play(mid, mode=mode)

def cmd_playout(args: List[str]) -> None:
    """Force playback of a slot through the selected MIDI output device.
    Usage: playout [slot]
    If slot omitted plays last recording. Auto-scans output device if none selected.
    """
    if not Consts.recorded_midis:
        _err("No recordings to play.")
        return
    slot: Optional[int] = None
    if args:
        if args[0].isdigit():
            slot = int(args[0])
        else:
            _err("Slot must be a number.")
            return
    mid = Consts.recorded_midis[slot] if slot is not None else Consts.recorded_midis[-1]
    # Ensure output device selected
    if not Consts.selected_midi_output_name:
        Ports.scan_midi_outputs()
        if not Consts.selected_midi_output_name:
            _err("No MIDI output device selected.", "Use 'scan output' to choose one.")
            return
    Playback.choose_and_play(mid, mode='output')


def cmd_rerecord(args: List[str]) -> None:
    if not Consts.recorded_midis:
        _err("No slots to re-record.")
        return
    if not _input_port_name:
        _err("No input selected.", "Run 'scan input' first.")
        return
    if not args or not args[0].isdigit():
        logger.user("Usage: rerecord <index>")
        return
    idx = int(args[0])
    if not (0 <= idx < len(Consts.recorded_midis)):
        _err("Index out of range.")
        return
    new_mid = Sequencer.record_midi(_input_port_name)
    if new_mid:
        Consts.recorded_midis[idx] = new_mid
        logger.info(f"Slot {idx} replaced.")


def cmd_quit(args: List[str]) -> None:
    raise SystemExit(0)

def cmd_playmode(args: List[str]) -> None:
    """Set default playback mode used when play is invoked without a mode.
    Usage: playmode audible | playmode output
    """
    if not args:
        logger.user(f"Current default playback mode: {Consts.DEFAULT_PLAYBACK_MODE}")
        logger.user("Usage: playmode <audible|output>")
        return
    choice = args[0].lower()
    if choice in ('audible', 'output'):
        Consts.DEFAULT_PLAYBACK_MODE = choice
        logger.user(f"Default playback mode set to: {choice}")
    else:
        _err("Invalid playmode.", "Use 'audible' or 'output'.")

def cmd_remove(args: List[str]) -> None:
    """Remove a recorded slot by index.
    Usage: remove <index>
    """
    if not Consts.recorded_midis:
        _err("No recordings to remove.")
        return
    if not args or not args[0].isdigit():
        logger.user("Usage: remove <index>")
        return
    idx = int(args[0])
    if not (0 <= idx < len(Consts.recorded_midis)):
        _err("Index out of range.")
        return
    # Remove both midi and offset
    del Consts.recorded_midis[idx]
    del Consts.midi_offsets[idx]
    logger.user(f"Removed slot {idx}.")
    # Reindex doesn't require action since list order remains; offsets align

def cmd_import(args: List[str]) -> None:
    """Import MIDI files into recording slots.
    Usage:
      import <file.mid>            # single file
      import <dir>                 # all .mid/.midi in directory
      import <file1.mid> <file2.mid> ...
    """
    import os
    import mido
    if not args:
        logger.user("Usage: import <file.mid|dir|multiple files>")
        return
    added = 0
    for path in args:
        if os.path.isdir(path):
            # Bulk import directory
            for entry in sorted(os.listdir(path)):
                full = os.path.join(path, entry)
                if entry.lower().endswith(('.mid', '.midi')) and os.path.isfile(full):
                    try:
                        mid = mido.MidiFile(full)
                        Consts.recorded_midis.append(mid)
                        Consts.midi_offsets.append(0.0)
                        added += 1
                        logger.user(f"Imported: {full}")
                    except Exception as e:
                        logger.error(f"Failed to import '{full}': {e}")
        else:
            if not path.lower().endswith(('.mid', '.midi')):
                _err(f"Not a MIDI file: {path}")
                continue
            if not os.path.isfile(path):
                _err(f"File not found: {path}")
                continue
            try:
                mid = mido.MidiFile(path)
                Consts.recorded_midis.append(mid)
                Consts.midi_offsets.append(0.0)
                added += 1
                logger.user(f"Imported: {path}")
            except Exception as e:
                logger.error(f"Failed to import '{path}': {e}")
    if added:
        logger.user(f"Import complete. {added} file(s) added.")
    else:
        logger.warning("No files imported.")

# Register commands
registry.register('scan', cmd_scan, 'Scan devices: scan input | scan output')
registry.register('record', cmd_record, 'Record: --play --save --click[=BPM] (metronome) --along (play merged tracks)')
registry.register('status', cmd_status, 'List recorded takes and offsets.')
registry.register('offset', cmd_offset, 'List or set offsets (auto-play on set): offset list | offset set <i> <secs>')
registry.register('merge', cmd_merge, 'Merge all takes and play.')
registry.register('save', cmd_save, 'Save last or save <index>.')
registry.register('play', cmd_play, 'Play recording: play [slot] [audible|output]')
registry.register('playout', cmd_playout, 'Play via MIDI output device: playout [slot]')
registry.register('rerecord', cmd_rerecord, 'Re-record a slot: rerecord <index>.')
registry.register('quit', cmd_quit, 'Exit program.')
registry.register('playmode', cmd_playmode, 'Get/set default playback mode: playmode [audible|output]')
registry.register('remove', cmd_remove, 'Remove a recorded slot: remove <index>')
registry.register('import', cmd_import, 'Import MIDI files or directory: import <file|dir|files>')
registry.register('help', lambda a: registry.show_help(a), 'Show help or help <command>.')


def run_cli(prompt: str = 'midi> ') -> None:
    """Runs the command loop until quit."""
    setup_readline()
    logger.user("Type 'help' for commands. Tab to auto-complete. Up/Down for history. Ctrl+C clears line. Ctrl+D or 'quit' to exit.")
    while True:
        try:
            line = input(prompt)
        except EOFError:
            logger.info("EOF received. Exiting.")
            break
        except KeyboardInterrupt:
            # Ctrl+C during typing: clear current line and continue
            logger.user("^C")
            continue
        if line.strip().lower() in ('quit', 'exit'):  # convenience
            break
        registry.execute(line)
