# dmp_cleaner

A safe command-line tool for finding and deleting Windows crash-dump files
(`.dmp`, `.mdmp`, `.hdmp`) to reclaim disk space.

Windows and applications write crash dumps automatically when they fail. They are
useful while diagnosing the crash, but afterwards they are pure dead weight. Basically, a
single kernel or application dump can be several gigabytes. This tool locates them
and lets you delete them, with multiple guard rails so you never remove something
you actually need. On the author's machine it reclaimed about **70 GB**.

## Features

- **Dry-run by default** — run it without `--delete` and it only *shows* what it
  found; nothing is deleted until you explicitly ask.
- **Typed confirmation** — deletion requires typing `yes` at an interactive prompt,
  and is aborted automatically if no interactive confirmation is possible.
- **Location allowlist** — in a full-disk scan, only files in recognized
  crash-dump locations are deleted by default. Files whose `.dmp` extension is
  ambiguous (e.g. **Oracle Data Pump** database exports) are listed for review but
  kept untouched.
- **Symlink / junction safe** — reparse points are skipped, so the scan cannot
  follow a junction out of scope or loop forever.
- **Keep the newest** — `--keep-newest N` preserves the N most recent dumps in case
  you still need them for root-cause analysis.
- **Age filter** — `--older-than N` targets only dumps older than N days.
- **Robust deletion** — files that are read-only or in use are handled gracefully
  and reported, never crashing the run.

## Requirements

- Windows
- Python 3.6 or newer
- An **elevated (Administrator)** Command Prompt or PowerShell, so the tool can
  reach system folders such as `C:\Windows\Minidump`. Without elevation it still
  runs, but system locations are skipped.

## How to use the script

Open **CMD or PowerShell as administrator**, change into the folder that contains
the script, and run one of the commands below.

> **Note:** on some systems the command is `py` instead of `python`. If `python`
> does nothing (or opens the Microsoft Store), use `py`, for example:
>
> ```
> C:\Users\LazarPC\Documents\dump_script>py dmp_cleaner.py --full --delete
> ```

**Option 1 — Find dumps in the standard locations.**

```
python dmp_cleaner.py
```

Nothing is deleted.

**Option 2 — Find and delete dumps from the standard locations.**

```
python dmp_cleaner.py --delete
```

**Option 3 — Scan the entire C: drive.**

```
python dmp_cleaner.py --full
```

Shows recognized and unknown dumps separately. Nothing is deleted.

**Option 4 — Scan the entire C: drive and delete only the recognized dumps.**

```
python dmp_cleaner.py --full --delete
```

Unknown dumps are listed but not deleted.

**Option 5 — Scan the entire C: drive and include all dumps in one list.**

```
python dmp_cleaner.py --full --include-unknown
```

Nothing is deleted.

**Option 6 — Scan the entire C: drive and delete all dumps found, including unknown ones.**

```
python dmp_cleaner.py --full --include-unknown --delete
```

Flags combine freely, e.g. `python dmp_cleaner.py --full --delete --keep-newest 1`.

### Options

| Flag | Description |
|------|-------------|
| `--delete` | Delete the files found (asks for confirmation first). Without it, the tool only previews. |
| `--full` | Scan the whole system drive instead of only known dump locations. |
| `--include-unknown` | With `--full`, also delete `.dmp` files that are *not* in a recognized dump location. |
| `--older-than N` | Only consider dumps older than N days. |
| `--keep-newest N` | Keep the N most recent dumps (never delete them). |

## How it decides what is safe to delete

Locations scanned by default (without `--full`):

- `...\AppData\Local\CrashDumps` (per-user and service profiles)
- `C:\Windows\Minidump` and `C:\Windows\MEMORY.DMP`
- `C:\Windows\LiveKernelReports`
- `%ProgramData%\Microsoft\Windows\WER` (Windows Error Reporting)
- SQL Server `...\MSSQL\Log` crash minidumps

With `--full`, the tool scans the entire drive, but — unless you pass
`--include-unknown` — it only deletes files that sit in a recognized dump location
(`CrashDumps`, `Minidump`, `WER`, `LiveKernelReports`, `Crashpad`, `Temp`,
SQL `SQLDmpr`, `MEMORY.DMP`). Everything else — for example an **Oracle Data Pump**
export, which also uses the `.dmp` extension but is a real database backup — is
shown in a separate "skipped" list so you can review it before deciding.

## Safety notes

- Always run the preview first and read the list before using `--delete`.
- The `.dmp` extension is **not** exclusive to crash dumps. Treat anything in the
  "skipped / unknown" list as potentially important data.
- The tool never deletes a file it did not show you.

## Screenshots

![Preview scan of standard dump locations](screenshots/s1.png)

Running the script with no flags scans the standard crash-dump locations and
lists what it found (10 files, 17.54 MB) — a preview only, nothing is deleted
yet.

![Deleting the previewed files](screenshots/s2.png)

Running again with `--delete` shows the same list, asks for typed confirmation
(`da`), and then deletes the files, freeing 17.54 MB.

![Full-disk scan skipping unrecognized dump files](screenshots/s3.png)

A `--full --delete` scan checks the entire `C:` drive. It warns that `.dmp` is
not exclusive to crash dumps, skips 1 file (302.17 MB) that sits outside the
recognized dump locations, and only deletes the 9 recognized dump files it
found (409.23 MB).

![Deleting the unrecognized file with --include-unknown](screenshots/s4.png)

Adding `--include-unknown` to a `--full --delete` scan also targets the
previously skipped file, asks for confirmation, and deletes it too (302.17 MB
freed).

## Example output

```
Looking for dump files...
  Scanning: C:\Users\You\AppData\Local\CrashDumps
  ...

Found 9 files, 16.22 MB in total:

        Size  Modified          Path
     3.64 MB  2026-12-02 18:24  C:\Users\You\AppData\Local\CrashDumps\app.exe.14068.dmp
     ...

This was a preview only - nothing was deleted.
To delete, run again with --delete
```
