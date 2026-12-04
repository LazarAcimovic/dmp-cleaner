"""
dmp_cleaner.py - finds and (optionally) deletes dump files (.dmp, .mdmp, .hdmp) on Windows.

Open Command Prompt or PowerShell AS ADMINISTRATOR, then:

    python dmp_cleaner.py                  # preview only, nothing is deleted
    python dmp_cleaner.py --delete         # delete, after confirmation
    python dmp_cleaner.py --keep-newest 1  # keep the newest file (for root-cause analysis)
    python dmp_cleaner.py --older-than 7   # only files older than 7 days
    python dmp_cleaner.py --full           # scan the whole system drive, not just known locations
    python dmp_cleaner.py --full --include-unknown  # also include .dmp outside known dump locations

Note: in --full mode, without --include-unknown, ONLY files in known dump locations
are deleted (CrashDumps, Minidump, WER, LiveKernelReports, Crashpad, Temp, SQL
SQLDmpr, MEMORY.DMP). Other .dmp files (e.g. Oracle Data Pump export databases) are
only listed - they are not deleted unless you explicitly include them with --include-unknown.

Options can be combined, e.g.: python dmp_cleaner.py --delete --keep-newest 1
"""

import argparse
import ctypes
import glob
import os
import stat
import sys
import time
from datetime import datetime

EXTENSIONS = (".dmp", ".mdmp", ".hdmp")
FILE_ATTRIBUTE_REPARSE_POINT = 0x400

# Directories we reliably know hold crash dumps (and not, e.g., Oracle Data Pump
# export databases). In --full mode only files from these locations are deleted by
# default; everything else is listed but not deleted without --include-unknown.
RECOGNIZED_DIR_MARKERS = (
    os.sep + "crashdumps" + os.sep,
    os.sep + "minidump" + os.sep,
    os.sep + "livekernelreports" + os.sep,
    os.sep + "wer" + os.sep,
    os.sep + "crashpad" + os.sep,
    os.sep + "dumps" + os.sep,
    os.sep + "temp" + os.sep,
)


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def known_locations():
    """Folders and files where Windows and applications store crash dumps."""
    windir = os.environ.get("SystemRoot", r"C:\Windows")
    drive = os.environ.get("SystemDrive", "C:") + "\\"
    program_data = os.environ.get("ProgramData", r"C:\ProgramData")
    program_files = [
        os.environ.get("ProgramFiles", r"C:\Program Files"),
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
    ]

    folders = [
        os.path.join(windir, "Minidump"),
        os.path.join(windir, "LiveKernelReports"),
        os.path.join(windir, "System32", "config", "systemprofile", "AppData", "Local", "CrashDumps"),
        os.path.join(program_data, "Microsoft", "Windows", "WER"),
    ]
    folders += glob.glob(os.path.join(drive, "Users", "*", "AppData", "Local", "CrashDumps"))
    for pf in program_files:
        folders += glob.glob(os.path.join(pf, "Microsoft SQL Server", "*", "MSSQL", "Log"))

    single_files = [os.path.join(windir, "MEMORY.DMP")]

    return (
        [f for f in folders if os.path.isdir(f)],
        [f for f in single_files if os.path.isfile(f)],
    )


def is_recognized_dump(path):
    """True if the file lies in a known crash-dump location."""
    norm = os.path.normcase(path)
    name = os.path.basename(norm)
    if name == "memory.dmp":
        return True
    if name.startswith("sqldmpr"):  # SQL Server crash minidump
        return True
    return any(marker in norm for marker in RECOGNIZED_DIR_MARKERS)


def walk(root):
    """Recursively walk a folder, skipping junctions/symlinks and inaccessible folders."""
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        st = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if getattr(st, "st_file_attributes", 0) & FILE_ATTRIBUTE_REPARSE_POINT:
                        continue  # prevents loops and double counting
                    if stat.S_ISDIR(st.st_mode):
                        stack.append(entry.path)
                    elif entry.name.lower().endswith(EXTENSIONS):
                        yield entry.path, st.st_size, st.st_mtime
        except OSError:
            continue  # no access (e.g. System Volume Information)


def file_info(path):
    st = os.stat(path)
    return path, st.st_size, st.st_mtime


def fmt_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.2f} {unit}"
        n /= 1024


def collect(full_scan):
    found = {}
    if full_scan:
        roots = [os.environ.get("SystemDrive", "C:") + "\\"]
        extra = []
    else:
        roots, extra = known_locations()

    for root in roots:
        print(f"  Scanning: {root}")
        for item in walk(root):
            found[os.path.normcase(item[0])] = item
    for path in extra:
        try:
            found[os.path.normcase(path)] = file_info(path)
        except OSError:
            pass
    return list(found.values())


def delete_file(path):
    try:
        os.remove(path)
        return True
    except PermissionError:
        try:
            os.chmod(path, stat.S_IWRITE)  # clear the read-only attribute and retry
            os.remove(path)
            return True
        except OSError:
            return False
    except OSError:
        return False


def main():
    parser = argparse.ArgumentParser(description="Finds and deletes .dmp files.")
    parser.add_argument("--delete", action="store_true", help="delete the files found (after confirmation)")
    parser.add_argument("--full", action="store_true", help="scan the whole system drive")
    parser.add_argument("--older-than", type=int, metavar="DAYS", help="only files older than N days")
    parser.add_argument("--keep-newest", type=int, default=0, metavar="N", help="keep the N newest files")
    parser.add_argument("--include-unknown", action="store_true",
                        help="(with --full) also delete .dmp files outside known dump locations")
    args = parser.parse_args()

    if args.keep_newest < 0:
        parser.error("--keep-newest must not be negative")
    if args.older_than is not None and args.older_than < 0:
        parser.error("--older-than must not be negative")

    if sys.platform != "win32":
        print("This script is intended for Windows.")
        return

    if not is_admin():
        print("WARNING: not running as administrator - system folders will not be accessible.\n")

    if args.full:
        print("WARNING: --full scans the whole drive. Some .dmp files are not crash dumps")
        print("(e.g. Oracle Data Pump export databases). Review the list before deleting.\n")

    print("Looking for dump files...")
    files = collect(args.full)

    unknown = []
    if args.full and not args.include_unknown:
        unknown = [f for f in files if not is_recognized_dump(f[0])]
        files = [f for f in files if is_recognized_dump(f[0])]

    if unknown:
        unknown.sort(key=lambda f: f[1], reverse=True)
        skipped_total = sum(f[1] for f in unknown)
        print(f"\nSKIPPING {len(unknown)} files ({fmt_size(skipped_total)}) outside known dump locations.")
        print("They may not be crash dumps (e.g. Oracle Data Pump export). Review them and,")
        print("if you want to delete them too, run again with --include-unknown:\n")
        for path, size, mtime in unknown:
            print(f"  {fmt_size(size):>10}  {datetime.fromtimestamp(mtime):%Y-%m-%d %H:%M}  {path}")

    if args.older_than is not None:
        cutoff = time.time() - args.older_than * 86400
        files = [f for f in files if f[2] < cutoff]

    files.sort(key=lambda f: f[2], reverse=True)  # newest first
    kept = files[: args.keep_newest]
    files = files[args.keep_newest:]

    if kept:
        print("\nKeeping (newest):")
        for path, size, mtime in kept:
            print(f"  {fmt_size(size):>10}  {datetime.fromtimestamp(mtime):%Y-%m-%d %H:%M}  {path}")

    if not files:
        print("\nNo dump files to delete.")
        return

    files.sort(key=lambda f: f[1], reverse=True)  # display by size
    total = sum(f[1] for f in files)

    print(f"\nFound {len(files)} files, {fmt_size(total)} in total:\n")
    print(f"  {'Size':>10}  {'Modified':<16}  Path")
    for path, size, mtime in files:
        print(f"  {fmt_size(size):>10}  {datetime.fromtimestamp(mtime):%Y-%m-%d %H:%M}  {path}")

    if not args.delete:
        print("\nThis was a preview only - nothing was deleted.")
        print("To delete, run again with --delete")
        return

    try:
        answer = input(f"\nDelete {len(files)} files ({fmt_size(total)})? Type 'yes' to confirm: ")
    except EOFError:
        print("Cancelled (no interactive confirmation).")
        return
    if answer.strip().lower() != "yes":
        print("Cancelled.")
        return

    freed, failed = 0, []
    for path, size, _ in files:
        if delete_file(path):
            freed += size
        else:
            failed.append(path)

    print(f"\nFreed: {fmt_size(freed)}")
    if failed:
        print(f"Could not delete {len(failed)} files (in use or no permission):")
        for path in failed:
            print(f"  {path}")


if __name__ == "__main__":
    main()
