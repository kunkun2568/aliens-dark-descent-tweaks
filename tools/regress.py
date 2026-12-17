#!/usr/bin/env python3
"""Regression check for uasset_probe.py: re-run the whole-asset scan and the editable-value export,
then compare them with the saved baselines and report anything the parser could read before but
cannot now. Reads only; the baselines change just with --update.

Usage:
    regress.py            compare, exit 1 if anything was lost
    regress.py --update   also overwrite runtime\\probe-batch.txt and runtime\\editable-values.tsv
"""
import argparse
import collections
import os
import subprocess
import sys

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXTRACT = os.path.join(PROJ, r"runtime\extract\data")
SCAN = os.path.join(PROJ, r"runtime\probe-batch.txt")
VALUES = os.path.join(PROJ, r"runtime\editable-values.tsv")
TOP = 45
UNPARSED, TRAILING = "<unparsed>", "<trailing bytes>"
# a property tag that carries no value; it is not data and is not listed
NOT_DATA = (UNPARSED, TRAILING, "UberGraphFrame")


def run(mode, extra):
    p = subprocess.run([sys.executable, "-I", os.path.join(PROJ, r"tools\uasset_probe.py"), mode, EXTRACT] + extra,
                       capture_output=True)
    return p.stdout.decode("gbk", "replace"), p.stderr.decode("gbk", "replace")


def scan(text):
    """class -> [asset count, property names, other lines]"""
    out, cur = {}, None
    for line in text.splitlines():
        if line.startswith("== "):
            head = line[3:].rsplit("  (", 1)
            cur = head[0]
            out[cur] = [int(head[1].rstrip(" assets)")), [], []]
        elif cur is not None and line.startswith("   properties:"):
            out[cur][1] = [x.strip() for x in line[len("   properties:"):].split(",")]
        elif cur is not None:
            out[cur][2].append(line)
    return out


def scan_check(old, new):
    bad = gained = 0
    for k in sorted(set(old) | set(new)):
        if k not in old or k not in new:
            print("   !! class only in the %s scan: %s" % ("old" if k in old else "new", k))
            bad += 1
            continue
        (n0, names0, rest0), (n1, names1, rest1) = old[k], new[k]
        # the scan lists only the TOP most common names per class; when that cut is reached the row
        # names of a table are an arbitrary subset, so they are not compared
        rows_counted = len(names0) < TOP and len(names1) < TOP
        lost = [x for x in names0 if x not in names1 and x not in NOT_DATA
                and (rows_counted or not x.startswith("Row["))]
        unparsed0, unparsed1 = names0.count(UNPARSED), names1.count(UNPARSED)
        trailing0, trailing1 = names0.count(TRAILING), names1.count(TRAILING)
    # a class that used to be wholly unparsed and now reads with a remainder has improved
        worse = unparsed1 > unparsed0 or (unparsed1 == unparsed0 and trailing1 > trailing0)
        if n0 != n1 or lost or worse or rest0 != rest1:
            bad += 1
            print("   !! %s: assets %d -> %d, lost %s, more undecoded: %s, sample lines changed: %s" % (
                k, n0, n1, lost, worse, rest0 != rest1))
        elif names0 != names1:
            gained += 1
    return bad, gained


def values_check(old_text, new_text):
    """rows are compared as multisets: a path may legitimately occur more than once"""
    def rows(text):
        return collections.Counter(tuple(l.split("\t")) for l in text.splitlines() if l.strip() and not l.startswith("#"))
    old, new = rows(old_text), rows(new_text)
    missing, extra = old - new, new - old
    old_keys = collections.Counter(r[:2] for r in old.elements())
    hit = sorted({r[0].split("Content/")[-1] for r in missing.elements()})
    print("   values old/new: %d / %d   assets old/new: %d / %d   rows no longer produced: %d (in %d asset(s)), new rows: %d" % (
        sum(old.values()), sum(new.values()), len({r[0] for r in old.elements()}), len({r[0] for r in new.elements()}),
        sum(missing.values()), len(hit), sum(extra.values())))
    for a in hit[:6]:
        print("      %s" % a)
    for r in list(missing)[:10]:
        same_key = sorted(x[3] for x in extra.elements() if x[:2] == r[:2])
        print("   !! %s: %s  %s  %s -> %s" % ("gone" if r[:2] not in {x[:2] for x in new.elements()} else "changed",
                                              r[0].split("Content/")[-1], r[1], r[3], same_key or "-"))
    return sum(missing.values())


def main():
    sys.stdout.reconfigure(encoding="gbk", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--update", action="store_true", help="overwrite the two baselines with this run")
    a = ap.parse_args()
    scan_text, err = run("batch", ["--top", str(TOP)])
    values_text, err2 = run("values", [])
    print("scan  :", scan_text.splitlines()[0] if scan_text else "(no output)", err.strip())
    print("values:", err2.strip())
    print("\nclasses:")
    bad, gained = scan_check(scan(open(SCAN, encoding="gbk", errors="replace").read()), scan(scan_text))
    print("   %d class(es) read better than the baseline" % gained)
    print("values:")
    lost = values_check(open(VALUES, encoding="gbk", errors="replace").read(), values_text)
    if a.update:
        with open(SCAN, "w", encoding="gbk", newline="\n") as f:
            f.write(scan_text)
        with open(VALUES, "w", encoding="gbk", newline="\n") as f:
            f.write(values_text)
        print("baselines updated")
    print("\nREGRESSIONS: %d   (--update accepts this run as the new baseline)" % (bad + lost))
    return 1 if bad + lost else 0


if __name__ == "__main__":
    sys.exit(main())
