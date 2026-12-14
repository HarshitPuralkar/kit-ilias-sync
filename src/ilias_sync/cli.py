"""Command line: ilias-sync setup | discover | adopt | run | status | schedule."""

import argparse
import getpass
import logging
import logging.handlers
import random
import shutil
import sys
import time

from . import __version__, adopt, auth, paths, pferd_bridge, rebuild, schedule
from .config import ConfigError, load, set_course_id
from .lock import AlreadyRunning, RunLock
from .state import State
from .sync import run_sync

log = logging.getLogger("ilias_sync")


def _setup_logging(verbose: bool) -> None:
    paths.ensure_app_dirs()
    handler = logging.handlers.RotatingFileHandler(
        paths.logs_dir() / "ilias-sync.log", maxBytes=1_000_000, backupCount=5, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    console = logging.StreamHandler()
    console.setFormatter(logging.Formatter("%(message)s"))
    console.setLevel(logging.DEBUG if verbose else logging.INFO)
    root.addHandler(console)
    root.setLevel(logging.DEBUG if verbose else logging.INFO)


def _yes(prompt: str, assume_yes: bool) -> bool:
    if assume_yes:
        return True
    return input(f"{prompt} [y/N] ").strip().lower() in {"y", "yes", "j", "ja"}


# --- commands --------------------------------------------------------------------------


def cmd_setup(args) -> int:
    cfg = load()
    print(f"KIT account: {cfg.username}")
    if not auth.has_password(cfg.username) or _yes("A password is already stored. Replace it?", False):
        auth.save_password(cfg.username, getpass.getpass("KIT password: "))
        print("Password saved to the Keychain.")
    if not auth.load_totp_secret(cfg.username) or _yes("A TOTP secret is already stored. Replace it?", False):
        print("Paste the TOTP setup key from KIT's token page (the text under the QR code).")
        print("Press Enter without a key if your KIT account has no 2FA token.")
        while True:
            key = getpass.getpass("TOTP setup key: ").strip()
            if not key:
                print("No TOTP key stored. Logins that ask for a 2FA code will fail until you add one.")
                break
            try:
                auth.save_totp_secret(cfg.username, key)
                print("TOTP secret saved to the Keychain.")
                break
            except ValueError as e:
                print(e)
    print("\nNext: `ilias-sync discover` to find your courses on ILIAS.")
    return 0


def cmd_discover(args) -> int:
    cfg = load()
    found = pferd_bridge.discover_courses(cfg, paths.app_dir() / "discover", verbose=args.verbose)
    print(f"{len(found)} courses on your ILIAS dashboard:")
    for c in found:
        print(f"  {c.id:>8}  {c.title}")
    print()
    missing = 0
    for course in cfg.courses:
        if course.id:
            print(f"  ok       {course.name} (id {course.id})")
            continue
        hit = pferd_bridge.match_course(course.title, found)
        if hit is None:
            missing += 1
            print(f"  MISSING  {course.name}: no single dashboard course contains {course.title!r}.")
            continue
        if args.write:
            set_course_id(cfg.path, course.name, hit.id)
        print(f"  {'saved' if args.write else 'found'}    {course.name} -> {hit.title} (id {hit.id})")
    if missing:
        print(
            "\nFor a missing course, set `title` to part of its ILIAS name, or set `id` by hand"
            " (the number after crs_ in the course's permanent link). If it is not on your"
            " dashboard, add it to your ILIAS favourites."
        )
    if not args.write:
        print("\nRe-run with --write to save the ids into config.toml.")
    return 1 if missing else 0


def cmd_adopt(args) -> int:
    cfg = load()
    state = State(paths.state_path())
    course = cfg.course(args.course)
    if not course.id:
        print(f"{course.name} has no ILIAS id yet. Run `ilias-sync discover --write` first.")
        return 1
    print(f"Downloading {course.name} once into a staging folder to compare files ...")
    staging = adopt.stage_course(cfg, course, verbose=args.verbose)
    try:
        p = adopt.plan(
            course, adopt.index_folder(staging), adopt.index_folder(course.folder(cfg.root)), staging
        )
        print(adopt.format_plan(p))
        if not p.pairs:
            return 0
        if _yes("\nApply this?", args.yes):
            adopt.apply(cfg, state, p)
            print(f"Adopted {len(p.pairs)} files.")
        else:
            print("Nothing changed.")
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return 0


def cmd_rebuild(args) -> int:
    cfg = load()
    courses = [cfg.course(n) for n in args.course] if args.course else cfg.courses
    try:
        with RunLock(paths.lock_path()):
            state = State(paths.state_path())
            try:
                plans = [rebuild.plan(cfg, state, c) for c in courses]
                plans = [p for p in plans if p.delete or p.missing]
                if not plans:
                    print("Nothing to rebuild: no downloaded files are tracked.")
                    return 0
                for p in plans:
                    print(rebuild.format_plan(p) + "\n")
                total = sum(len(p.delete) for p in plans)
                print("Adopted files, your own files and .versions are not touched.")
                if not _yes(f"Delete these {total} files so the next run downloads them again?", args.yes):
                    print("Nothing changed.")
                    return 0
                for p in plans:
                    rebuild.apply(cfg, state, p)
            finally:
                state.close()
    except AlreadyRunning as e:
        print(f"{e}. Try again when it has finished.")
        return 1
    print("Done. Now run `ilias-sync run` to download them with the new names.")
    return 0


def cmd_run(args) -> int:
    cfg = load()
    if args.scheduled and cfg.schedule.jitter_minutes:
        delay = random.uniform(0, cfg.schedule.jitter_minutes * 60)
        log.info("scheduled run: waiting %.0f s before starting", delay)
        time.sleep(delay)
    try:
        with RunLock(paths.lock_path()):
            state = State(paths.state_path())
            try:
                summary = run_sync(cfg, state, only=args.course or None, verbose=args.verbose)
            finally:
                state.close()
    except AlreadyRunning as e:
        log.info("%s; skipping this run", e)
        return 0
    except PermissionError as e:
        log.error(
            "macOS blocked access to %s. Give Python Full Disk Access (see README, 'Scheduling').", e.filename
        )
        return 1
    log.info(summary.headline())
    if summary.report_path:
        log.info("report: %s", summary.report_path)
    if summary.skipped:
        log.warning("skipped (no ILIAS id): %s", ", ".join(summary.skipped))
    return 1 if summary.failed else 0


def cmd_status(args) -> int:
    cfg = load()
    state = State(paths.state_path())
    print(f"Folder:    {cfg.root}")
    print(f"Account:   {cfg.username}")
    print(f"Password:  {'in Keychain' if auth.has_password(cfg.username) else 'MISSING (run setup)'}")
    print(f"2FA:       {'in Keychain' if auth.load_totp_secret(cfg.username) else 'MISSING (run setup)'}")
    times = ", ".join(cfg.schedule.times)
    print(f"Schedule:  {times if schedule.is_installed() else 'not installed'}")
    print("\nCourses:")
    for c in cfg.courses:
        ident = f"id {c.id}" if c.id else "NO ID (run discover)"
        print(f"  {c.name:<32} {ident:<18} {state.file_count(c.name)} files tracked")
    runs = state.recent_runs(5)
    if runs:
        print("\nRecent runs:")
        for r in runs:
            print(f"  {r.started_at}  {r.status:<7} {r.message or ''}")
    return 0


def cmd_schedule(args) -> int:
    if args.action == "off":
        print("Schedule removed." if schedule.uninstall() else "No schedule was installed.")
        return 0
    cfg = load()
    path = schedule.install(cfg)
    print(f"Installed {path}: runs at {', '.join(cfg.schedule.times)} (+ up to {cfg.schedule.jitter_minutes} min).")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ilias-sync", description=__doc__)
    parser.add_argument("--version", action="version", version=f"ilias-sync {__version__}")
    parser.add_argument("-v", "--verbose", action="store_true", help="show PFERD's detailed output")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("setup", help="store your KIT password and TOTP secret in the Keychain")
    p = sub.add_parser("discover", help="find your courses' ILIAS ids on the dashboard")
    p.add_argument("--write", action="store_true", help="save the ids into config.toml")
    p = sub.add_parser("adopt", help="pair files you already have with their ILIAS items")
    p.add_argument("course", help="course name from config.toml")
    p.add_argument("-y", "--yes", action="store_true", help="apply without asking")
    p = sub.add_parser("run", help="sync now")
    p.add_argument("--course", action="append", help="only this course (repeatable)")
    p.add_argument("--scheduled", action="store_true", help=argparse.SUPPRESS)
    p = sub.add_parser("rebuild", help="delete downloaded files so the next run fetches them again")
    p.add_argument("--course", action="append", help="only this course (repeatable)")
    p.add_argument("-y", "--yes", action="store_true", help="delete without asking")
    sub.add_parser("status", help="show setup, courses and recent runs")
    p = sub.add_parser("schedule", help="install or remove the launchd schedule")
    p.add_argument("action", choices=["on", "off"])

    args = parser.parse_args(argv)
    _setup_logging(args.verbose)
    handlers = {
        "setup": cmd_setup,
        "discover": cmd_discover,
        "adopt": cmd_adopt,
        "rebuild": cmd_rebuild,
        "run": cmd_run,
        "status": cmd_status,
        "schedule": cmd_schedule,
    }
    try:
        return handlers[args.cmd](args)
    except ConfigError as e:
        log.error("Config problem: %s", e)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
