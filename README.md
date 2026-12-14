# kit-ilias-sync

Keeps a local copy of your **KIT ILIAS** lecture slides, exercise sheets and solutions on
your Mac. Three times a day it logs in (password + 2FA, no typing), checks your courses,
downloads only what is new, sorts it into `Lectures/` and `Exercises/` per course, gives
every file a readable name, and tells you with a macOS notification.

```
~/Desktop/KIT/Study Material/
  Algorithms II/
    Lectures/
      Lec_03_Shortest_Path_Algorithms.pdf
      Lec_07_Network_Flows.pdf                 <- new today
      .versions/Lec_05_Maximum_Flows.2026-12-15_0740.pdf   <- before the lecturer's fix
    Exercises/
      Exercise_Sheet_03.pdf
      Exercise_Sheet_03_Solutions.pdf
  Robotics I/
    Lectures/
    Exercises/
```

Built on [PFERD](https://github.com/Garmelon/PFERD), the KIT students' ILIAS downloader,
which does the Shibboleth login and the crawling. This project adds what a hands-off,
scheduled setup needs on top.

## What it does

| | |
|---|---|
| **Login** | KIT Shibboleth SSO through PFERD. The password and the TOTP secret live in the macOS Keychain; the 6-digit 2FA code is generated on the fly. A run never prompts, so it never hangs. |
| **Only your courses** | A fixed list in `config.toml`. `discover` finds their ILIAS ids on your dashboard. |
| **Only slides, sheets, solutions** | Every course stores things differently, so each file is sorted by its own path and name: anything under an *Übung / Exercise / Blatt / Tutorium / Lösung* folder or with such a name goes to `Exercises/` (old exams too); *Vorlesung / Lecture / Folien / Slides*, numbered topic folders (`01B. Machine Learning 101/`) and any other PDF go to `Lectures/`. Skipped: your own submissions and feedback, folders of a previous term (`winter term 2025-2026`, `WS 25/26`), web pages, videos, forums, links. |
| **Readable names** | `Lec_NN_Topic.pdf`, `Lec_04_Dynamics_Annotated.pdf`, `Exercise_Sheet_NN_Topic.pdf`, `Exercise_Sheet_NN_Solutions.pdf`, `Exercise_NN_Topic.pdf` (tutorial slides), `Exercise_Sheet_NN_<file>.py` (code and data for a sheet). Number and topic come from a numbered folder or the file name (years like 2026 or WS2627 never count), else from the PDF's title or first line. |
| **Incremental** | Unchanged files are never downloaded again, even after renaming. |
| **Re-uploads** | When a lecturer replaces a file, the new version is downloaded and the old one kept in `.versions/` (an APFS clone, so it costs no space until it differs). |
| **Your own files** | Notes and files you added are never touched or deleted. Files you downloaded before can be *adopted* so they are not downloaded twice. |
| **Schedule** | launchd at 07:40, 13:20, 20:50 (+ up to 15 min random delay), outside the lecture slots. A slot missed while the Mac slept runs on wake. |
| **Polite to ILIAS** | One request at a time with a delay, as the PFERD maintainers ask for KIT ILIAS. |

## Setup

Needs macOS and Python 3.11 or newer (`brew install python@3.12`).

```sh
git clone https://github.com/HarshitPuralkar/kit-ilias-sync.git ~/Code/kit-ilias-sync
cd ~/Code/kit-ilias-sync
python3 -m venv .venv && .venv/bin/pip install -e .
mkdir -p ~/.ilias-sync && cp config.example.toml ~/.ilias-sync/config.toml
```

1. **Edit `~/.ilias-sync/config.toml`.** Set `username` to your KIT account (`uxxxx`).
   The 7 courses and the folder are already filled in.
2. **Get a TOTP setup key.** On KIT's token management page (my.scc.kit.edu, *Token
   management*), add a new **Smartphone Token** (TOTP). When it shows the QR code, also copy
   the text key under it. Scan the QR code with your authenticator app as usual (the
   iOS/macOS Passwords app works too), so both produce the same 6-digit codes. If you only
   have an `otpauth://totp/...?secret=...` link, paste the whole link; `setup` takes the
   secret out of it. Treat the key like a password: it only goes into `setup`.
3. **Store your credentials:** `.venv/bin/ilias-sync setup` asks for your KIT password and
   that key, and saves both to the Keychain (service `ilias-sync`). Nothing is written to disk.
4. **Find your courses:** `.venv/bin/ilias-sync discover --write`. It reads *My Courses and
   Groups* and the dashboard and writes each course's ILIAS id into the config. If one is
   not found, set its `title` to part of its ILIAS name, or its `id` by hand (the number in
   the course's permanent link).
5. **Adopt files you already have** (once per course that has some):
   `.venv/bin/ilias-sync adopt "Algorithms II"`. It downloads the course once to compare,
   shows what it will pair and move under their final names, and asks before changing anything.
6. **First sync:** `.venv/bin/ilias-sync run`. Check the folders. If a course is sorted
   wrong, adjust it (see below), then `rebuild --course NAME` and `run` again.
7. **Allow background access to the Desktop** (next section), then
   **schedule it:** `.venv/bin/ilias-sync schedule on`, and check with
   `.venv/bin/ilias-sync status`.

### Allow background access to the Desktop

macOS protects `~/Desktop`. A scheduled run has no window to ask for permission, so give
Python access once: *System Settings > Privacy & Security > Full Disk Access*, click +,
press ⌘⇧G and paste the path printed by

```sh
cd ~/Code/kit-ilias-sync && python3 -c "import os; print(os.path.realpath('.venv/bin/python'))"
```

Make sure its toggle is on. To test a background run right away:
`launchctl kickstart gui/$(id -u)/de.kit.ilias-sync`. It waits a random 0 to 15 minutes,
then `tail ~/.ilias-sync/logs/ilias-sync.log` shows the result.

Without this, scheduled runs fail with a "macOS blocked access" message in the log.

## Commands

| Command | |
|---|---|
| `ilias-sync run [--course NAME]` | Sync now (all courses, or some) |
| `ilias-sync status` | Credentials, course ids, files tracked, last runs |
| `ilias-sync discover [--write]` | List dashboard courses and match them to the config |
| `ilias-sync adopt COURSE [-y]` | Pair existing files with their ILIAS items |
| `ilias-sync rebuild [--course NAME] [-y]` | Lists, then deletes, the files the tool downloaded, so the next `run` fetches them again with the current sorting and names. Adopted files, your own files and `.versions` stay. |
| `ilias-sync setup` | Store or replace password and TOTP key |
| `ilias-sync schedule on/off` | Install or remove the launchd job |
| `-v` | Show PFERD's detailed output (put before the command) |

Logs: `~/.ilias-sync/logs/`. Reports of each run with changes: `~/.ilias-sync/reports/`.

## When a course is sorted wrong

Every course can override the defaults in `config.toml`:

```toml
[[course]]
name = "Robotics I"
title = "Robotics I"
lecture_keywords = ["vorlesung", "kapitel"]      # this course calls its slides "Kapitel"
skip_keywords = ["Probeklausur"]                 # never download anything with this in its path
extra_rules = """
Organisatorisches --> !
"Zusatzmaterial/Folien" --> Lectures
"""
```

`extra_rules` use [PFERD's transform syntax](https://github.com/Garmelon/PFERD/blob/master/CONFIG.md#transformation-rules)
and are tried before the built-in rules. After changing any of these, run
`ilias-sync rebuild --course "Robotics I"` and then `ilias-sync run` to re-sort what is already there.

## How it fits together

```
launchd ──> ilias-sync run
              ├─ config.toml        courses, folder, keywords, schedule
              ├─ rules.py           sorting + adoption + rename rules -> PFERD transforms
              ├─ versions.py        APFS snapshot before, .versions/ after
              ├─ pferd_bridge.py    in-memory PFERD config, one kit-ilias-web crawler per course
              │    └─ auth.py       Keychain password + TOTP code (registered into PFERD)
              ├─ naming.py          Lec_NN_Topic.pdf for new downloads
              ├─ state.py           SQLite: runs, files, adoptions, renames
              └─ notify.py          macOS notification + Markdown report
```

## Development

```sh
.venv/bin/pip install -e '.[dev]'
.venv/bin/pytest
```

The tests never touch the network or your Keychain. `tests/test_real_pferd.py` runs the
real PFERD engine with its `local` crawler standing in for ILIAS, so sorting, renaming,
re-runs and re-uploads are checked end to end.

## Notes

- For personal use with your own account, on files you already have access to. Keep it to
  the default schedule; ILIAS is a shared service.
- Your password and TOTP secret never leave the Keychain and are never written to disk by
  this tool. Anyone who can use your unlocked Mac account could read them, as they could
  open ILIAS in your browser.

## License

MIT. PFERD is MIT-licensed by its authors.
