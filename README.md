# kit-ilias-sync

[![tests](https://github.com/HarshitPuralkar/kit-ilias-sync/actions/workflows/tests.yml/badge.svg)](https://github.com/HarshitPuralkar/kit-ilias-sync/actions/workflows/tests.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![macOS](https://img.shields.io/badge/platform-macOS-lightgrey)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

**A hands-off sync of KIT ILIAS course material to your Mac.** Three times a day it signs in
to KIT's SSO (password and two-factor code, no typing), checks your courses, downloads only
what is new or changed, sorts it into `Lectures/` and `Exercises/`, gives every file a name
that says what it is, and sends you a notification.

```
Study Material/
├── AI & IT-Security/
│   ├── Lectures/
│   │   ├── Lec_01B_Machine_Learning_101.pdf
│   │   ├── Lec_02_From_Security_Data_to_Features.pdf
│   │   └── Lec_02_From_Security_Data_to_Features_Condensed.pdf
│   └── Exercises/
│       ├── Exercise_Sheet_02_From_Security_Data_to_Features.pdf
│       └── Exercise_Sheet_02_bow.py
└── Robotics I/
    ├── Lectures/
    │   ├── Lec_04_Dynamics.pdf
    │   ├── Lec_04_Dynamics_Annotated.pdf
    │   └── .versions/Lec_05_Control.2026-12-15_0740.pdf   ← kept when the lecturer re-uploaded
    └── Exercises/
        ├── Exercise_Sheet_01.pdf
        └── Exercise_Sheet_01_Solutions.pdf
```

## The problem

ILIAS is where KIT lecturers publish slides, exercise sheets and solutions, but every course
organises them differently: numbered topic folders, a "Lecture Content" folder with five
sub-folders, last semester's slides next to this semester's, everything flat in the root.
File names range from `blatt_03.pdf` to `Robotics-I-Exercise-01-WS2627_Solutions.pdf` to
`mlsec-ml101.pdf`. Checking seven courses by hand, several times a week, and keeping a tidy
local copy is tedious and easy to fall behind on.

## What it does

| | |
|---|---|
| **Unattended login** | KIT Shibboleth SSO with two-factor authentication. The password and the TOTP secret live in the macOS Keychain and the 6-digit code is generated at login time, so a scheduled run never prompts and never hangs. |
| **Only what matters** | Lecture slides, exercise sheets, solutions and tutorial slides. Skipped: your own submissions and feedback, folders from previous terms, web pages, videos, forums and links. |
| **Adapts to each course** | Every file is classified by its own path and name, not by a fixed folder layout (see [Sorting](#sorting-and-naming)). Per-course overrides live in the config. |
| **Readable names** | `Lec_NN_Topic`, `Exercise_Sheet_NN_Topic`, `Exercise_Sheet_NN_Solutions`, with tags like `Annotated` or `Condensed` kept. Numbers and topics come from folder and file names; years and semesters are never mistaken for lecture numbers. |
| **Incremental and idempotent** | Unchanged files are never downloaded twice, even after being renamed. Runs are locked, so two never overlap. |
| **Version history** | When a lecturer replaces a file, the new version is downloaded and the old one kept in `.versions/` as an APFS clone (no extra space until the content differs). |
| **Respects existing files** | Files you downloaded by hand can be *adopted*: matched to their ILIAS item by content hash or final name, and never fetched again. Your own notes are never touched. |
| **Scheduled** | A launchd agent at 07:40, 13:20 and 20:50 with a random delay of up to 15 minutes. A slot missed while the Mac slept runs on wake. |
| **Polite** | One request at a time with a delay between them, as the PFERD maintainers ask for KIT's ILIAS. |

## How it works

```
launchd (3×/day)
   └── ilias-sync run
         ├── config.py        courses, target folder, keywords, schedule (~/.ilias-sync/config.toml)
         ├── rules.py         per-course sorting rules → PFERD transform rules
         ├── versions.py      APFS-clone snapshot before the run, .versions/ after
         ├── pferd_bridge.py  in-memory PFERD config, one kit-ilias-web crawler per course
         │     └── auth.py    Keychain password + TOTP authenticators, registered into PFERD
         ├── naming.py        Lec_NN_Topic.pdf for every new download
         ├── state.py         SQLite: runs, files, adoptions, renames
         └── notify.py        macOS notification + Markdown report
```

A run, step by step:

1. Take a lock, load the config, and snapshot every tracked file as an APFS clone.
2. Generate PFERD transform rules per course from the config and the SQLite state:
   adopted files, earlier renames, skip rules, then the sorting rules.
3. Run PFERD's `kit-ilias-web` crawler for each course. It logs in through our Keychain/TOTP
   authenticators and downloads only files whose remote timestamp is newer than the local copy.
4. Read PFERD's per-course report. Files that changed get their old copy moved into
   `.versions/`; new files are renamed to their proper name and the rename is recorded, so the
   next run maps the ILIAS item straight onto the renamed file.
5. Record the run, write a report, and send one notification ("3 new in Robotics I").

## Design decisions

- **Build on [PFERD](https://github.com/Garmelon/PFERD) instead of writing a scraper.** PFERD
  is the KIT students' ILIAS downloader. It already handles the Shibboleth flow, the 2FA page,
  ILIAS's HTML and its quirks, and it is maintained as KIT changes things. This project uses
  it as a library (its authenticator and crawler registries) and adds what a hands-off setup
  needs: non-interactive 2FA, per-course classification, naming, versioning, adoption, state,
  scheduling and notifications.
- **TOTP secret in the Keychain, not a prompt.** A scheduled job cannot wait for a human. The
  KIT token is a standard TOTP, so storing its secret in the login Keychain (like a password
  manager would) and computing the code with `pyotp` keeps runs unattended without writing
  any credential to disk. If a code would repeat within the same 30-second window, the
  authenticator waits for the next one.
- **All sorting is PFERD transform rules.** Rules are generated per course and decide a
  file's destination *before* it is downloaded, so skipped material is never fetched. Every
  rule sees the raw ILIAS path, which matters because some courses have ILIAS folders that are
  themselves called `Lectures` or `Exercises`.
- **Renames are remembered, not recomputed.** Once a file has been renamed, an exact rule maps
  its ILIAS path to the new name. PFERD then sees the existing file and skips it, which keeps
  runs incremental.
- **Versioning with APFS clones.** Copy-on-write clones (`cp -c`) make a full pre-run snapshot
  practically free, and only files that actually changed keep a copy.
- **Fail loudly, never block.** A rejected password or 2FA code fails the run with a message
  that says what to do, instead of prompting. Missing macOS permissions are detected and
  explained in the log.

## Sorting and naming

Each file is classified by its own path and name (first match wins):

1. Your hand-written `extra_rules` for that course
2. Files you adopted, and files renamed in earlier runs
3. **Skipped:** submissions, feedback, `skip_keywords`, folders of a previous term
   (`winter term 2025-2026`, `WS 25/26`), `.html`
4. **Exercises/:** old exams; anything under or named like *Übung, Exercise, Blatt, Tutorium,
   Lösung, Solution, Sheet*
5. **Lectures/:** anything under or named like *Vorlesung, Lecture, Folien, Slides*; anything in
   a numbered topic folder; any other PDF
6. Everything else is skipped

Real examples from the courses this was built for:

| On ILIAS | Saved as |
|---|---|
| `01B. Machine Learning 101/mlsec-ml101.pdf` | `Lectures/Lec_01B_Machine_Learning_101.pdf` |
| `02. From Security Data to Features/Exercise/AISEC-ex02.pdf` | `Exercises/Exercise_Sheet_02_From_Security_Data_to_Features.pdf` |
| `Lecture Content/Lecture (slides, annotated)/Robotics-I-Chapter-04-Dynamics_annotated.pdf` | `Lectures/Lec_04_Dynamics_Annotated.pdf` |
| `Lecture Content/Lecture (slides, winter term 2025-2026)/…` | skipped (previous term) |
| `Lecture Content/Exercise (solutions)/Robotics-I-Exercise-01-WS2627_Solutions.pdf` | `Exercises/Exercise_Sheet_01_Solutions.pdf` |
| `Exercises/Exercise #2: Policy Gradients/ex_02_policy_gradients.ipynb` | `Exercises/Exercise_Sheet_02_Policy_Gradients.ipynb` |
| `Exercises/Exercise #1: Tabular RL/Submission/…` | skipped (your submission) |
| `Lectures/Lecture 06: Hash-Based Signatures.pdf` | `Lectures/Lec_06_Hash_Based_Signatures.pdf` |
| `Exercise Sheets/Geometric_Deep_Learning_2026_Exercise_Sheet_3.pdf` | `Exercises/Exercise_Sheet_03.pdf` |
| `Exercises1.pdf`, `Solution1.pdf` | `Exercises/Exercise_Sheet_01.pdf`, `Exercises/Exercise_Sheet_01_Solutions.pdf` |

If a lecture's name carries no topic at all, the topic is read from the PDF's title or first
line.

## Setup

Needs macOS, Python 3.11 or newer (`brew install python@3.12`) and a KIT account.

```sh
git clone https://github.com/HarshitPuralkar/kit-ilias-sync.git ~/Code/kit-ilias-sync
cd ~/Code/kit-ilias-sync
python3 -m venv .venv && .venv/bin/pip install -e .
mkdir -p ~/.ilias-sync && cp config.example.toml ~/.ilias-sync/config.toml
```

1. **Edit `~/.ilias-sync/config.toml`.** Set `username` to your KIT account (`uxxxx`), `root`
   to the folder for your course material, and list your courses (`name` is the local folder,
   `title` part of the ILIAS course title).
2. **Get a TOTP setup key.** On KIT's token management page (my.scc.kit.edu), add a new
   **Smartphone Token** (TOTP). When it shows the QR code, also copy the text key under it, and
   scan the QR code with your authenticator app as usual (the iOS/macOS Passwords app works
   too), so both produce the same codes. A whole `otpauth://totp/...?secret=...` link is
   accepted as well. Treat the key like a password.
3. **Store your credentials:** `.venv/bin/ilias-sync setup` saves your password and that key
   to the Keychain (service `ilias-sync`). Nothing is written to disk.
4. **Find your courses:** `.venv/bin/ilias-sync discover --write` reads *My Courses and Groups*
   and writes each course's ILIAS id into the config. If one is not found, set its `id` by hand
   (the number in the course's permanent link).
5. **Adopt files you already have** (optional, once per course):
   `.venv/bin/ilias-sync adopt "Algorithms II"` downloads the course once to a staging folder,
   shows which files it will pair and move, and asks before changing anything.
6. **First sync:** `.venv/bin/ilias-sync run`, then check the folders.
7. **Allow background access** (below), then `.venv/bin/ilias-sync schedule on` and check with
   `.venv/bin/ilias-sync status`.

### Allow background access to the Desktop

macOS protects `~/Desktop` and `~/Documents`. A scheduled run has no window to ask for
permission, so if your `root` is in one of them, give the virtual environment's Python access
once: *System Settings → Privacy & Security → Full Disk Access*, click **+**, press **⌘⇧G** and
paste the path printed by

```sh
cd ~/Code/kit-ilias-sync && python3 -c "import os; print(os.path.realpath('.venv/bin/python'))"
```

To test a background run right away: `launchctl kickstart gui/$(id -u)/de.kit.ilias-sync`.
It waits a random 0–15 minutes, then `tail ~/.ilias-sync/logs/ilias-sync.log` shows the result.

## Commands

| Command | |
|---|---|
| `ilias-sync run [--course NAME]` | Sync now (all courses, or some) |
| `ilias-sync status` | Credentials, course ids, files tracked, recent runs |
| `ilias-sync discover [--write]` | Find your courses' ILIAS ids |
| `ilias-sync adopt COURSE [-y]` | Pair files you already have with their ILIAS items |
| `ilias-sync rebuild [--course NAME] [-y]` | List, then delete, the files this tool downloaded, so the next `run` fetches them again with the current rules. Adopted files, your own files and `.versions/` stay. |
| `ilias-sync setup` | Store or replace the password and TOTP key |
| `ilias-sync schedule on\|off` | Install or remove the launchd agent |
| `-v` | Show PFERD's detailed output (before the command) |

Logs are in `~/.ilias-sync/logs/`, and a Markdown report of every run with changes is in
`~/.ilias-sync/reports/`.

## Adjusting a course

Every course can override the defaults in `config.toml`:

```toml
[[course]]
name = "Robotics I"
title = "Robotics I"
lecture_keywords = ["vorlesung", "kapitel"]   # this course calls its slides "Kapitel"
skip_keywords = ["Probeklausur"]              # never download anything with this in its path
extra_rules = """
Organisatorisches --> !
"Zusatzmaterial/Folien" --> Lectures
"""
```

`extra_rules` use [PFERD's transform syntax](https://github.com/Garmelon/PFERD/blob/master/CONFIG.md#transformation-rules)
and are tried before the built-in rules. After a change, run
`ilias-sync rebuild --course "Robotics I"` and `ilias-sync run` to re-sort what is already there.

## Testing

```sh
.venv/bin/pip install -e '.[dev]'
.venv/bin/pytest
```

103 tests, run in CI on macOS and Ubuntu with Python 3.11 and 3.13. They never touch the
network or your Keychain (an in-memory keyring stands in). They cover:

- sorting and naming against real ILIAS paths from seven KIT courses with different layouts;
- term detection (which semester counts as "previous"), TOTP handling, config validation;
- adoption by content hash and by name, rebuild, and versioning;
- an end-to-end test (`tests/test_real_pferd.py`) that runs the real PFERD engine, with its
  `local` crawler standing in for ILIAS, through a first sync, a no-op re-run, a new upload, a
  lecturer's re-upload (versioned) and a rebuild.

## Security and responsible use

- For personal use with your own KIT account, on material you already have access to. The
  downloaded files stay on your machine; nothing is uploaded or shared. Course material is
  the lecturers' work: don't redistribute it.
- The password and TOTP secret are stored only in the macOS Keychain and are never logged or
  written to disk by this tool. Anyone with access to your unlocked macOS account could read
  them, just as they could open ILIAS in your browser.
- Keep the default schedule. ILIAS is a shared university service, and the crawler is
  deliberately slow (one request at a time, with a delay).
- This is a student project and is not affiliated with or endorsed by KIT.

## Limitations

- macOS only (Keychain, launchd, APFS clones, notifications). The sorting and naming core is
  platform-independent.
- Depends on KIT's login flow and ILIAS's HTML, through PFERD. When KIT changes them, a PFERD
  update is usually needed (the dependency is pinned to the 3.10 series).
- Classification is heuristic. Unusual layouts may need a per-course `skip_keywords` or
  `extra_rules` entry.

## Acknowledgements

[PFERD](https://github.com/Garmelon/PFERD) by Garmelon and contributors does the heavy lifting
for login and crawling.

## License

MIT, see [LICENSE](LICENSE). PFERD is MIT-licensed by its authors.
