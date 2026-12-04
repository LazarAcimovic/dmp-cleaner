"""
dmp_cleaner.py - pronalazi i (opciono) brise dump fajlove (.dmp, .mdmp, .hdmp) na Windows-u.

Pokreni Command Prompt ili PowerShell KAO ADMINISTRATOR, pa:

    python dmp_cleaner.py                  # samo prikaz, nista se ne brise
    python dmp_cleaner.py --delete         # brisanje, uz potvrdu
    python dmp_cleaner.py --keep-newest 1  # sacuvaj najnoviji fajl (za analizu uzroka)
    python dmp_cleaner.py --older-than 7   # samo fajlovi stariji od 7 dana
    python dmp_cleaner.py --full           # skenira ceo sistemski disk, ne samo poznate lokacije
    python dmp_cleaner.py --full --include-unknown  # ukljuci i .dmp van poznatih dump lokacija

Napomena: u --full rezimu se, bez --include-unknown, brisu SAMO fajlovi u poznatim
dump lokacijama (CrashDumps, Minidump, WER, LiveKernelReports, Crashpad, Temp, SQL
SQLDmpr, MEMORY.DMP). Ostali .dmp fajlovi (npr. Oracle Data Pump export baze) se
samo prikazuju - ne brisu se dok ih izricito ne ukljucis sa --include-unknown.

Opcije se mogu kombinovati, npr: python dmp_cleaner.py --delete --keep-newest 1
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

# Direktorijumi za koje pouzdano znamo da sadrze crash dump-ove (ne i, npr., Oracle
# Data Pump export baze). U --full rezimu se podrazumevano brisu samo fajlovi iz ovih
# lokacija; ostali se prikazuju, ali se ne brisu bez --include-unknown.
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
    """Folderi i fajlovi u kojima Windows i programi cuvaju crash dump-ove."""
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
    """True ako fajl lezi u poznatoj lokaciji za crash dump-ove."""
    norm = os.path.normcase(path)
    name = os.path.basename(norm)
    if name == "memory.dmp":
        return True
    if name.startswith("sqldmpr"):  # SQL Server crash minidump
        return True
    return any(marker in norm for marker in RECOGNIZED_DIR_MARKERS)


def walk(root):
    """Rekurzivno prolazi kroz folder, preskace junction-e/symlinkove i nedostupne foldere."""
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
                        continue  # sprecava petlje i duplo brojanje
                    if stat.S_ISDIR(st.st_mode):
                        stack.append(entry.path)
                    elif entry.name.lower().endswith(EXTENSIONS):
                        yield entry.path, st.st_size, st.st_mtime
        except OSError:
            continue  # nema pristupa (npr. System Volume Information)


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
        print(f"  Skeniram: {root}")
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
            os.chmod(path, stat.S_IWRITE)  # skini read-only atribut i probaj ponovo
            os.remove(path)
            return True
        except OSError:
            return False
    except OSError:
        return False


def main():
    parser = argparse.ArgumentParser(description="Pronalazi i brise .dmp fajlove.")
    parser.add_argument("--delete", action="store_true", help="obrisi pronadjene fajlove (uz potvrdu)")
    parser.add_argument("--full", action="store_true", help="skeniraj ceo sistemski disk")
    parser.add_argument("--older-than", type=int, metavar="DANA", help="samo fajlovi stariji od N dana")
    parser.add_argument("--keep-newest", type=int, default=0, metavar="N", help="sacuvaj N najnovijih fajlova")
    parser.add_argument("--include-unknown", action="store_true",
                        help="(uz --full) obrisi i .dmp fajlove van poznatih dump lokacija")
    args = parser.parse_args()

    if args.keep_newest < 0:
        parser.error("--keep-newest ne sme biti negativan broj")
    if args.older_than is not None and args.older_than < 0:
        parser.error("--older-than ne sme biti negativan broj")

    if sys.platform != "win32":
        print("Skripta je namenjena Windows-u.")
        return

    if not is_admin():
        print("UPOZORENJE: nisi pokrenuo kao administrator - sistemski folderi nece biti dostupni.\n")

    if args.full:
        print("UPOZORENJE: --full skenira ceo disk. Neki .dmp fajlovi nisu crash dump-ovi")
        print("(npr. Oracle Data Pump export baze). Pregledaj listu pre brisanja.\n")

    print("Trazim dump fajlove...")
    files = collect(args.full)

    unknown = []
    if args.full and not args.include_unknown:
        unknown = [f for f in files if not is_recognized_dump(f[0])]
        files = [f for f in files if is_recognized_dump(f[0])]

    if unknown:
        unknown.sort(key=lambda f: f[1], reverse=True)
        skipped_total = sum(f[1] for f in unknown)
        print(f"\nPRESKACEM {len(unknown)} fajlova ({fmt_size(skipped_total)}) van poznatih dump lokacija.")
        print("Mozda nisu crash dump-ovi (npr. Oracle Data Pump export). Pregledaj ih pa,")
        print("ako zelis i njih da obrises, pokreni ponovo sa --include-unknown:\n")
        for path, size, mtime in unknown:
            print(f"  {fmt_size(size):>10}  {datetime.fromtimestamp(mtime):%Y-%m-%d %H:%M}  {path}")

    if args.older_than is not None:
        cutoff = time.time() - args.older_than * 86400
        files = [f for f in files if f[2] < cutoff]

    files.sort(key=lambda f: f[2], reverse=True)  # najnoviji prvi
    kept = files[: args.keep_newest]
    files = files[args.keep_newest:]

    if kept:
        print("\nCuvam (najnoviji):")
        for path, size, mtime in kept:
            print(f"  {fmt_size(size):>10}  {datetime.fromtimestamp(mtime):%Y-%m-%d %H:%M}  {path}")

    if not files:
        print("\nNema dump fajlova za brisanje.")
        return

    files.sort(key=lambda f: f[1], reverse=True)  # prikaz po velicini
    total = sum(f[1] for f in files)

    print(f"\nPronadjeno {len(files)} fajlova, ukupno {fmt_size(total)}:\n")
    print(f"  {'Velicina':>10}  {'Izmenjen':<16}  Putanja")
    for path, size, mtime in files:
        print(f"  {fmt_size(size):>10}  {datetime.fromtimestamp(mtime):%Y-%m-%d %H:%M}  {path}")

    if not args.delete:
        print("\nOvo je bio samo pregled - nista nije obrisano.")
        print("Za brisanje pokreni ponovo sa --delete")
        return

    try:
        answer = input(f"\nObrisati {len(files)} fajlova ({fmt_size(total)})? Ukucaj 'da' za potvrdu: ")
    except EOFError:
        print("Otkazano (nema interaktivne potvrde).")
        return
    if answer.strip().lower() != "da":
        print("Otkazano.")
        return

    freed, failed = 0, []
    for path, size, _ in files:
        if delete_file(path):
            freed += size
        else:
            failed.append(path)

    print(f"\nOslobodjeno: {fmt_size(freed)}")
    if failed:
        print(f"Nije obrisano {len(failed)} fajlova (u upotrebi ili bez dozvole):")
        for path in failed:
            print(f"  {path}")


if __name__ == "__main__":
    main()
