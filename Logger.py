from __future__ import annotations

import logging
import sys
from typing import Dict, Callable

# --- 1. Logging Setup with Color Formatter ---

USER_LEVEL = 25  # Between INFO (20) and WARNING (30)
logging.addLevelName(USER_LEVEL, 'USER')

class ColoredFormatter(logging.Formatter): 
    """A custom formatter that adds color based on log level and includes file/function details."""
    
    # ANSI Color Codes
    GREY = "\x1b[38;20m"
    YELLOW = "\x1b[33;20m"
    RED = "\x1b[31;20m"
    BOLD_RED = "\x1b[31;1m"
    GREEN = "\x1b[32;20m"
    BLUE = "\x1b[34;20m"
    RESET = "\x1b[0m"

    # New format to include file, function, and line number
    LOG_PREFIX_FORMAT = "[%(filename)s:%(funcName)s:%(lineno)d] "
    
    FORMATS: Dict[int, str] = {
        logging.DEBUG: GREY + 'DEBUG: ' + RESET + GREY + LOG_PREFIX_FORMAT + "%(message)s" + RESET,
        logging.INFO: GREEN + 'INFO: ' + RESET + GREEN + LOG_PREFIX_FORMAT + "%(message)s" + RESET,
        # USER level: plain white (no prefix, no metadata)
        USER_LEVEL: RESET + "%(message)s" + RESET,
        logging.WARNING: YELLOW + 'WARNING: ' + RESET + YELLOW + LOG_PREFIX_FORMAT + "%(message)s" + RESET,
        logging.ERROR: RED + 'ERROR: ' + RESET + RED + LOG_PREFIX_FORMAT + "%(message)s" + RESET,
        logging.CRITICAL: BOLD_RED + 'FATAL: ' + RESET + BOLD_RED + LOG_PREFIX_FORMAT + "%(message)s" + RESET
    }

    def format(self, record: logging.LogRecord) -> str:
        # Fallback format includes the new details without color
        default_fmt = "%(levelname)s: " + self.LOG_PREFIX_FORMAT + "%(message)s"
        # If USER level, override to plain message only
        if record.levelno == USER_LEVEL:
            default_fmt = "%(message)s"
        log_fmt = self.FORMATS.get(record.levelno, default_fmt)
        
        # The formatter handles injecting the fields (filename, funcName, lineno)
        formatter = logging.Formatter(log_fmt)
        return formatter.format(record)

def get_logger(name: str) -> logging.Logger:
    # Configure the root logger
    logger = logging.getLogger(name)
    # Setting to INFO by default, change to DEBUG to see raw MIDI messages
    logger.setLevel(logging.DEBUG) 

    # Create console handler and add the color formatter
    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(logging.DEBUG) 
    c_formatter = ColoredFormatter()
    ch.setFormatter(c_formatter)

    if not logger.handlers: 
        logger.addHandler(ch)

    # Add convenience method .user(message)
    def user(self: logging.Logger, msg: str, *args, **kwargs) -> None:
        if self.isEnabledFor(USER_LEVEL):
            self._log(USER_LEVEL, msg, args, **kwargs)
    if not hasattr(logger, 'user'):
        setattr(logger, 'user', user.__get__(logger, logging.Logger))  # type: ignore

    return logger
