#!/usr/bin/env python3
r"""Prove that native_store.py reads and rewrites the game's container headers exactly.

    python tools\native_store_selftest.py > evidence\<date>-目录头自检.txt

  1. every container header of the game is parsed with all its rules checked (bundle size, import
     offset, block length) and written back: the bytes must be identical
  2. from every container, sub-headers are cut (first package, last package, a middle block, a block
     of packages that import others, every seventh package): parsed again they must hold exactly the
     records and imports of those packages
  3. the old mods in backup\ are put through the same parse/write: identical, or reported as another
     layout that this builder does not write
  4. what retoc itself reads from the smallest game container

The game folder is only read.
"""
import glob
import os
import sys

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(PROJ, "tools"))
import native_store as ns  # noqa: E402
from paths import GAME_PAKS  # noqa: E402

WORK = os.path.join(PROJ, "runtime", "selftest")


def pick(h, keep):
    return [(h["ids"][i], h["entries"][i]) for i in keep]


def roundtrip(utoc, work, label, strict=True):
    """Parse the header of `utoc`, write it back, report."""
    cid = ns.header_id_in(utoc)
    data = ns.read_chunk(utoc, cid, work)
    try:
        h = ns.parse_header(data)
    except ns.StoreError as ex:
        return "%-44s another layout: %s" % (label, ex)
    again = ns.header_bytes(h["container_id"], pick(h, range(len(h["ids"]))))
    if again != data:
        extra = data[len(again):]
        if not strict and data.startswith(again) and extra == b"\x00" * len(extra):
            return "%-44s older layout: the same up to the end, then %d more zero bytes" % (label, len(extra))
        raise SystemExit("%s: written back it is not identical (%d vs %d bytes)" % (label, len(again), len(data)))
    return "%-44s ok: %5d packages, %6d imports, %7d bytes written back identical" % (
        label, len(h["ids"]), sum(len(r[5]) for r in h["entries"]), len(data))


def main():
    sys.stdout.reconfigure(encoding="gbk", errors="replace")
    os.makedirs(WORK, exist_ok=True)
    game = sorted(p for p in glob.glob(os.path.join(GAME_PAKS, "pakchunk*-WindowsNoEditor.utoc")))
    old = sorted(glob.glob(os.path.join(PROJ, r"backup\old-mods-2023-2025\**\*.utoc"), recursive=True))
    print("game containers: %d, old mods: %d" % (len(game), len(old)))
    print("== 1. parse (all rules checked) and write back")
    ok = 0
    lines = [roundtrip(u, WORK, os.path.basename(u)[:-5]) for u in game]
    lines += [roundtrip(u, WORK, "old mod " + os.path.basename(u)[:-5], strict=False) for u in old]
    for line in lines:
        print(line)
    ok = sum(" ok: " in line for line in lines)
    print("   identical after write: %d of %d (game %d of %d)" % (
        ok, len(lines), sum(" ok: " in line for line in lines[:len(game)]), len(game)))

    print("== 2. sub-headers (what a mod container holds: a few packages of one container)")
    cuts = 0
    for utoc in game:
        h = ns.read_header(utoc, WORK)
        n = len(h["ids"])
        blocks = [[0], [n - 1], [n // 2], [i for i in range(n) if h["entries"][i][5]][:5], list(range(0, n, max(1, n // 7)))]
        for keep in blocks:
            keep = sorted(set(keep))
            blob = ns.header_bytes(0x0BADF00D0BADF00D, pick(h, keep))
            cid = ns.header_chunk_id(0x0BADF00D0BADF00D)
            if ns.chunk_type(cid) != ns.HEADER or int.from_bytes(cid[:8], "little") != 0x0BADF00D0BADF00D:
                raise SystemExit("header chunk id is wrong: %s" % cid.hex())
            got = ns.parse_header(blob)
            want = pick(h, keep)
            if (got["ids"], got["entries"]) != ([w[0] for w in want], [w[1] for w in want]):
                raise SystemExit("%s: a sub-header of %d packages came back different" % (os.path.basename(utoc), len(keep)))
            cuts += 1
        print("   %-30s %d sub-headers read back with exactly their packages' records and imports" % (
            os.path.basename(utoc)[:-5], len(blocks)))
    print("   sub-headers read back correctly: %d" % cuts)

    print("== 3. what retoc itself reads from the smallest game container")
    for cid_hex, text in sorted(ns.store_entries(os.path.join(GAME_PAKS, "pakchunk1-WindowsNoEditor.utoc")).items()):
        print("   %s %s" % (cid_hex, text))
    if os.path.isdir(WORK):
        os.rmdir(WORK)
    print("SELFTEST PASSED")


if __name__ == "__main__":
    main()
