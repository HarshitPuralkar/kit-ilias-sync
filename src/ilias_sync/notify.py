"""macOS notifications through osascript. A no-op (log only) on other systems."""

import logging
import subprocess
import sys

log = logging.getLogger(__name__)


def _applescript_string(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def notify(title: str, message: str, subtitle: str | None = None) -> None:
    log.info("notification: %s: %s", title, message)
    if sys.platform != "darwin":
        return
    script = f"display notification {_applescript_string(message)} with title {_applescript_string(title)}"
    if subtitle:
        script += f" subtitle {_applescript_string(subtitle)}"
    try:
        subprocess.run(["osascript", "-e", script], check=False, capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as e:
        log.warning("could not show notification: %s", e)
