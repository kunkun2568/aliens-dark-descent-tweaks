#!/usr/bin/env python3
r"""Check built packages against the game. Read-only.

    python tools\verify_mod.py                 every package under dist\
    python tools\verify_mod.py zModTrackerRange ...

For each package it reads the three files in dist\<name>\ and reports
  - retoc verify
  - every data chunk against the game's chunk of the same id: how many bytes differ and where
  - the package records in its header against the records the game keeps for the same packages,
    and what retoc itself reads from both

Nothing is installed; the game folder is only read; the scratch folder runtime\verify is removed.
Exit code 0 only when every check passes.
"""
import glob
import os
import shutil
import sys

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(PROJ, "tools"))
import native_store as ns  # noqa: E402
from paths import GAME_PAKS  # noqa: E402

DIST = os.path.join(PROJ, "dist")
WORK = os.path.join(PROJ, "runtime", "verify")


class Game:
    def __init__(self, work):
        self.work = work
        self.containers = sorted(glob.glob(os.path.join(GAME_PAKS, "pakchunk*-WindowsNoEditor.utoc")))
        self.home, self._header, self._store = {}, {}, {}
        for utoc in self.containers:
            for cid, kind, _size, _path in ns.listing(utoc):
                if kind == "ExportBundleData":
                    self.home[bytes.fromhex(cid)] = utoc

    def header(self, utoc):
        if utoc not in self._header:
            self._header[utoc] = ns.read_header(utoc, self.work)
        return self._header[utoc]

    def store(self, utoc):
        if utoc not in self._store:
            self._store[utoc] = ns.store_entries(utoc)
        return self._store[utoc]


def check(name, game):
    folder = os.path.join(DIST, name)
    utoc = os.path.join(folder, name + "_P.utoc")
    files = [name + "_P." + ext for ext in ("pak", "utoc", "ucas")]
    missing = [f for f in files if not os.path.isfile(os.path.join(folder, f))]
    if missing:
        return False, "%s: missing %s" % (name, ", ".join(missing))
    if "verified" not in ns.retoc("verify", utoc):
        return False, "%s: retoc verify did not report 'verified'" % name
    chunks = ns.toc_chunk_ids(utoc)
    bundles = [c for c in chunks if ns.chunk_type(c) == ns.BUNDLE]
    headers = [c for c in chunks if ns.chunk_type(c) == ns.HEADER]
    if len(headers) != 1 or len(bundles) + 1 != len(chunks):
        return False, "%s: %d chunk(s) in the container, %d of them data" % (name, len(chunks), len(bundles))
    with open(os.path.join(GAME_PAKS, "pakchunk1-WindowsNoEditor.pak"), "rb") as f:
        if open(os.path.join(folder, name + "_P.pak"), "rb").read() != f.read():
            return False, "%s: the .pak is not a copy of the game's empty pakchunk1.pak" % name

    mine = ns.read_chunk(utoc, headers[0], game.work)
    header = ns.parse_header(mine)
    if headers[0] != ns.header_chunk_id(header["container_id"]):
        return False, "%s: header chunk id and container id disagree" % name
    listed = [int.from_bytes(c[:8], "little") for c in bundles]
    if sorted(listed) != header["ids"]:
        return False, "%s: the header lists %d package(s), the container holds %d data chunk(s)" % (
            name, len(header["ids"]), len(bundles))

    moved, spots, total = 0, [], 0
    for cid in bundles:
        if cid not in game.home:
            return False, "%s: chunk %s is not a package of this game" % (name, cid.hex())
        was = ns.read_chunk(game.home[cid], cid, game.work)
        now = ns.read_chunk(utoc, cid, game.work)
        if len(was) != len(now):
            return False, "%s: chunk %s is %d bytes, the game's is %d" % (name, cid.hex(), len(now), len(was))
        diff = [i for i, (x, y) in enumerate(zip(was, now)) if x != y]
        moved += len(diff)
        total += len(now)
        spots.append("%d@%d" % (len(diff), diff[0]) if diff else "0")
    records_ok = 0
    for pid, row in zip(header["ids"], header["entries"]):
        cid = pid.to_bytes(8, "little") + b"\x00\x00\x00\x02"
        if cid not in game.home:
            return False, "%s: the header lists package %016x, which the game does not have" % (name, pid)
        h = game.header(game.home[cid])
        if h["entries"][h["ids"].index(pid)] != row:
            return False, "%s: the record of package %016x differs from the game's" % (name, pid)
        records_ok += 1
    store = ns.store_entries(utoc)
    if set(store) != {c.hex() for c in bundles}:
        return False, "%s: retoc does not read %d package record(s) from the container" % (name, len(bundles))
    for cid in bundles:
        if store[cid.hex()] != game.store(game.home[cid])[cid.hex()]:
            return False, "%s: retoc reads a different record for %s than from the game" % (name, cid.hex())
    return True, "%-17s %3d asset(s)  %7d byte(s) of the game's chunks  %4d byte(s) different (per asset count@offset: %s)  records like the game's: %d of %d  retoc reads all %d  header %d byte(s)" % (
        name, len(bundles), total, moved, " ".join(spots), records_ok, len(bundles), len(store), len(mine))


def main():
    sys.stdout.reconfigure(encoding="gbk", errors="replace")
    names = sys.argv[1:] or sorted(d for d in os.listdir(DIST) if os.path.isdir(os.path.join(DIST, d)))
    os.makedirs(WORK, exist_ok=True)
    good = 0
    try:
        game = Game(WORK)
        for name in names:
            ok, line = check(name, game)
            good += ok
            print(("PASS " if ok else "FAIL ") + line)
    finally:
        shutil.rmtree(WORK, ignore_errors=True)
    print("%d of %d package(s) pass" % (good, len(names)))
    return 0 if good == len(names) and names else 1


if __name__ == "__main__":
    sys.exit(main())
