"""Where ilias-sync keeps its own files (config, state, logs, snapshots)."""

import os
from pathlib import Path


def app_dir() -> Path:
    """~/.ilias-sync, overridable with ILIAS_SYNC_HOME (used by the tests)."""
    override = os.environ.get("ILIAS_SYNC_HOME")
    return Path(override).expanduser() if override else Path("~/.ilias-sync").expanduser()


def config_path() -> Path:
    return app_dir() / "config.toml"


def state_path() -> Path:
    return app_dir() / "state.sqlite"


def lock_path() -> Path:
    return app_dir() / "run.lock"


def logs_dir() -> Path:
    return app_dir() / "logs"


def reports_dir() -> Path:
    return app_dir() / "reports"


def snapshots_dir() -> Path:
    return app_dir() / "snapshots"


def staging_dir() -> Path:
    return app_dir() / "staging"


def ensure_app_dirs() -> None:
    for d in (app_dir(), logs_dir(), reports_dir(), snapshots_dir()):
        d.mkdir(parents=True, exist_ok=True)
    os.chmod(app_dir(), 0o700)
