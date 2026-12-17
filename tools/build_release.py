"""Build the public release of the tweak pack from dist\\ + the two readmes + release.json.

Output, all under release\\ (git ignores it):
  release\\<name>-v<version>\\      the staged folder, which is what the zip holds
  release\\<name>-v<version>.zip   the archive to upload
  release\\SHA256SUMS.txt          hash and size of the zip

The package is installed the way most mods for this game are: the player copies the ASF folder into
the game folder. The zip holds the mod files, README.md, README_zh-CN.md and CHANGES.md.
It reads dist\\ (packages built by build_mod.py) and never touches the game folder or the network.
Run verify_mod.py first: this script only packs, it does not re-check the packages against the game.

Usage:  python tools\\build_release.py [--no-zip]
"""
import hashlib
import io
import json
import os
import re
import shutil
import sys
import zipfile

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(PROJ, "dist")
INST = os.path.join(PROJ, "installer")
REL = os.path.join(PROJ, "release")
SUFFIXES = (".pak", ".utoc", ".ucas")
READMES = (("README.md", "en"), ("README_zh-CN.md", "zh"))
# Things that must never appear in anything that leaves this machine (spelled in pieces so that this
# file does not itself contain them).
LEAKS = ("deepseek" + "-workspace", "Steam" + "Library", "D:" + "\\", "D:" + "/", "E:" + "\\", "E:" + "/",
         "145" + "34", "yun" + "@local", "_" + "\u667a\u80fd\u4f53")
ROW = re.compile(r"^\| `([^`]+)` \| `([^`]+)` \| ([^|]+) \| ([^|]+) \|$")


def sha256(path):
    with open(path, "rb") as h:
        return hashlib.sha256(h.read()).hexdigest()


def read_text(path):
    with io.open(path, encoding="utf-8-sig", newline="") as h:
        return h.read().replace("\r\n", "\n")


def write_bytes(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as h:
        h.write(data)


def write_text(path, text):
    write_bytes(path, text.replace("\r\n", "\n").encode("utf-8"))


def scan(path, label):
    """Refuse local paths and account names in a text file that is about to ship."""
    raw = open(path, "rb").read()
    text = raw.decode("utf-8-sig", "replace")
    hits = sorted(set(leak for leak in LEAKS if leak in text))
    if hits:
        raise SystemExit("%s: contains %s; fix it before building a release" % (label, ", ".join(hits)))


def fill_readme(text, github, lang, title):
    """Fill the title, and the source-code line only when the repository address is known."""
    out = []
    for line in text.split("\n"):
        if "{{GITHUB_LINE}}" in line:
            if github:
                out.append(("Source code and issue tracker: %s" if lang == "en" else "源码和问题反馈：%s") % github)
            continue
        out.append(line.replace("{{TITLE_EN}}", title).replace("{{TITLE_ZH}}", title))
    return "\n".join(out)


def changes_tables():
    """Asset | property | vanilla | changed-to rows from every package's CHANGES.md."""
    out = []
    for pkg in ORDER:
        path = os.path.join(DIST, pkg, "CHANGES.md")
        if not os.path.isfile(path):
            raise SystemExit("missing %s" % path)
        rows = []
        for line in read_text(path).split("\n"):
            m = ROW.match(line)
            if m and m.group(2) != "属性":
                rows.append(m.groups())
        out.append((pkg, rows))
    return out


cfg = json.load(io.open(os.path.join(PROJ, "release.json"), encoding="utf-8"))
ORDER = cfg["order"]
NAME = "%s-v%s" % (cfg["name"], cfg["version"])
built = sorted(d for d in os.listdir(DIST)
               if os.path.isdir(os.path.join(DIST, d)) and all(os.path.isfile(os.path.join(DIST, d, d + "_P" + s)) for s in SUFFIXES))
if sorted(ORDER) != built:
    raise SystemExit("release.json order (%d) does not match the packages in dist\\ (%d): %s"
                     % (len(ORDER), len(built), ", ".join(sorted(set(ORDER) ^ set(built)))))
for pkg in ORDER:
    if pkg not in cfg["titles"]:
        raise SystemExit("release.json: no title for %s" % pkg)

stage = os.path.join(REL, NAME)
if os.path.isdir(stage):
    shutil.rmtree(stage)  # our own previous build output inside release\
os.makedirs(stage)

# ---- readmes
for readme, lang in READMES:
    text = fill_readme(read_text(os.path.join(INST, readme)), cfg.get("github", ""), lang, cfg["title_" + lang])
    write_text(os.path.join(stage, readme), text)
    scan(os.path.join(stage, readme), readme)

# ---- mod files
file_count = 0
for pkg in ORDER:
    for s in SUFFIXES:
        fname = pkg + "_P" + s
        src = os.path.join(DIST, pkg, fname)
        dst = os.path.join(stage, "ASF", "Content", "Paks", pkg, fname)
        write_bytes(dst, open(src, "rb").read())
        file_count += 1

# ---- changes document
ch = ["# Changed values", "",
      "Every value this pack changes, next to the original, read from the game data of build %s."
      % cfg["game"]["buildid"], "",
      "每个改动值和它的原值，读自游戏版本 %s 的数据。" % cfg["game"]["buildid"], ""]
value_count = 0
for pkg, rows in changes_tables():
    ch.append("## %s" % pkg)
    ch.append("")
    ch.append("%s / %s" % (cfg["titles"][pkg]["en"], cfg["titles"][pkg]["zh"]))
    ch.append("")
    ch.append("| Asset | Property | Vanilla | Changed to |")
    ch.append("| --- | --- | --- | --- |")
    for asset, prop, old, new in rows:
        ch.append("| `%s` | `%s` | %s | %s |" % (asset, prop, old.strip(), new.strip()))
        value_count += 1
    ch.append("")
write_text(os.path.join(stage, "CHANGES.md"), "\n".join(ch))
scan(os.path.join(stage, "CHANGES.md"), "CHANGES.md")

total = sum(os.path.getsize(os.path.join(dp, f)) for dp, dn, fn in os.walk(stage) for f in fn)
print("staged: %s" % stage)
print("  packages %d, mod files %d, changed values %d, total %d bytes" % (len(ORDER), file_count, value_count, total))

if "--no-zip" in sys.argv[1:]:
    sys.exit(0)

# ---- zip
zpath = os.path.join(REL, NAME + ".zip")
if os.path.exists(zpath):
    os.remove(zpath)
with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for dp, dn, fn in os.walk(stage):
        dn.sort()
        for f in sorted(fn):
            full = os.path.join(dp, f)
            z.write(full, NAME + "/" + os.path.relpath(full, stage).replace("\\", "/"))
with zipfile.ZipFile(zpath) as z:
    bad = z.testzip()
    names = z.namelist()
EXTRA = len(READMES) + 1  # two readmes + CHANGES.md
if bad or len(names) != file_count + EXTRA:
    raise SystemExit("zip check failed: bad=%s count=%d" % (bad, len(names)))
digest = sha256(zpath)
size = os.path.getsize(zpath)
with io.open(os.path.join(REL, "SHA256SUMS.txt"), "w", encoding="utf-8", newline="\n") as h:
    h.write("%s  %s\n%d bytes, %d files\n" % (digest, os.path.basename(zpath), size, len(names)))
print("zip: %s" % zpath)
print("  %d bytes, %d files" % (size, len(names)))
print("  sha256 %s" % digest)
