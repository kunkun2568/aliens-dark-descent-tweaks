#!/usr/bin/env python3
"""Install, remove and list this project's mod packages in the game.

The only thing it ever touches under the game is a `Paks\\<package>\\` folder, and only when the
package was built here: `install` copies the three files of `dist\\<package>\\` and checks every
hash; `remove` deletes a folder only if everything in it is one of those three files with the
same hash as in `dist\\`. `install` and `remove` both refuse a folder that holds any other file.
Nothing in the game is overwritten, renamed or removed apart from our own three files.

Usage:
    install_mod.py list
    install_mod.py install <name> [<name> ...] | --all
    install_mod.py remove <name> [<name> ...] | --all
Installing is an action on the game folder: it needs the owner's go-ahead first.
`install_mod_selftest.py` runs all of this against a fake folder in scratch; run it after changing this file.
"""
import hashlib
import os
import re
import shutil
import sys

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(PROJ, "dist")


def _default_paks():
    """The game's Paks folder from tools\\paths.py; None when no game folder is configured yet."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        from paths import GAME_PAKS
        return GAME_PAKS
    except SystemExit:
        return None


PAKS = _default_paks()
SUFFIXES = (".pak", ".utoc", ".ucas")
NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]*")


def digest(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def ours(name):
    """{file name: path in dist} for a package, or None if it was not built here."""
    if not NAME.fullmatch(name) or not os.path.isdir(os.path.join(DIST, name)):
        return None
    files = {name + "_P" + s: os.path.join(DIST, name, name + "_P" + s) for s in SUFFIXES}
    return files if all(os.path.isfile(p) for p in files.values()) else None


def state(name):
    """'installed' / 'differs' / 'not built here' for a folder that sits in the game's Paks."""
    folder = os.path.join(PAKS, name)
    files = ours(name)
    if files is None:
        return "not built here"
    if not os.path.isdir(folder):
        return "absent"
    present = sorted(os.listdir(folder))
    if present != sorted(files) or any(digest(files[f]) != digest(os.path.join(folder, f)) for f in files):
        return "DIFFERS from dist"
    return "installed"


def vanilla_count():
    return len([f for f in os.listdir(PAKS) if os.path.isfile(os.path.join(PAKS, f))])


def do_list():
    if not os.path.isdir(PAKS):
        raise SystemExit("game folder not found: %s" % PAKS)
    print("Paks: %s   files directly in it: %d" % (PAKS, vanilla_count()))
    built = sorted(f for f in os.listdir(DIST) if os.path.isdir(os.path.join(DIST, f))) if os.path.isdir(DIST) else []
    folders = sorted(f for f in os.listdir(PAKS) if os.path.isdir(os.path.join(PAKS, f)))
    for n in sorted(set(built) | set(folders)):
        if n in built:
            print("  %-20s %s" % (n, state(n)))
        else:
            print("  %-20s folder in the game, not built here (left alone)" % n)


def foreign(name):
    """Anything in the game's folder for this package that is not one of its three files."""
    folder = os.path.join(PAKS, name)
    if not os.path.isdir(folder):
        return []
    return sorted(f for f in os.listdir(folder)
                  if f not in ours(name) or not os.path.isfile(os.path.join(folder, f)))


def names(args):
    if "--all" in args:
        return sorted(f for f in os.listdir(DIST) if ours(f))
    bad = [a for a in args if ours(a) is None]
    if bad:
        raise SystemExit("not a package built in dist\\: %s" % ", ".join(bad))
    return args


def do_install(args):
    for n in names(args):
        folder = os.path.join(PAKS, n)
        extra = foreign(n)
        if extra:
            raise SystemExit("%s: the folder in the game holds files that are not ours (%s); not touching it"
                             % (n, ", ".join(extra[:5])))
        os.makedirs(folder, exist_ok=True)
        for f, src in ours(n).items():
            shutil.copy2(src, os.path.join(folder, f))
        print("  %-20s %s" % (n, state(n)))
    print("files directly in Paks afterwards: %d" % vanilla_count())


def do_remove(args):
    for n in names(args):
        folder = os.path.join(PAKS, n)
        if not os.path.isdir(folder):
            print("  %-20s absent" % n)
            continue
        files = ours(n)
        for f in os.listdir(folder):
            p = os.path.join(folder, f)
            if f not in files or not os.path.isfile(p) or digest(p) != digest(files[f]):
                raise SystemExit("%s: %s is not one of our files; not touching the folder" % (n, f))
        for f in os.listdir(folder):
            os.remove(os.path.join(folder, f))
        os.rmdir(folder)
        print("  %-20s removed" % n)
    print("files directly in Paks afterwards: %d" % vanilla_count())


def main():
    sys.stdout.reconfigure(encoding="gbk", errors="replace")
    if len(sys.argv) < 2 or sys.argv[1] not in ("list", "install", "remove"):
        raise SystemExit(__doc__.strip().splitlines()[-1] + "\nusage: install_mod.py list | install <name|--all> | remove <name|--all>")
    if PAKS is None:
        raise SystemExit("Game folder not set: set ADD_GAME_DIR, or write the game folder into tools\\local.gamepath.")
    if sys.argv[1] == "list":
        do_list()
    elif len(sys.argv) < 3:
        raise SystemExit("give package names or --all")
    elif sys.argv[1] == "install":
        do_install(sys.argv[2:])
    else:
        do_remove(sys.argv[2:])


if __name__ == "__main__":
    main()
