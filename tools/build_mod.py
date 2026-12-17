#!/usr/bin/env python3
r"""Build mods from spec files, the way the game itself stores packages.

    python tools\build_mod.py specs\zModTrackerRange.json [more spec files...]

A spec looks like this:
    {
      "name": "zModTrackerRange",        ASCII letters / digits / _ ; the files are <name>_P.*
      "title": "可部署追踪器范围（H2）",
      "note": "free text, copied into CHANGES.md",
      "edits": [
        {"asset": "Blueprint/Data/MotionTracker/PDA_MotionTracker_Deployable",
         "set": {"fDist_Max": 9000}}
      ]
    }

How a package is built. Nothing re-encodes an asset:
  1. uasset_probe.patch_file() finds every value in the unpacked asset and returns the old and the
     new bytes (the copy it writes is kept for the read-back check in step 5c)
  2. the game's own chunk for that package is taken and exactly those bytes are replaced, after
     checking that the old bytes really stand there
  3. the container header is written in the game's own layout (native_store.py); each package's
     record and import list are copied from the container the game keeps it in
  4. retoc pack-raw writes the .utoc/.ucas (it only stores chunks and their hashes); the .pak is a
     byte copy of the game's empty pakchunk1-WindowsNoEditor.pak
  5. proof, all offline:
       a. read back from the packed container: every chunk is the game's chunk with only the listed
          bytes changed, and the header is what step 3 wrote
       b. what retoc reads out of the package records equals what it reads from the game's container
       c. retoc to-legacy converts the package back into .uasset/.uexp — the route the pristine
          extract took — and the result holds the same properties as the patched copy (references
          into other packages are compared by position only; their names need every game container)

Why not retoc to-zen: it writes an older header layout and reshapes the export data; packages made
that way mounted, but the game would not load from a save or start a game with them (2026-12-13).

It never installs anything: copying the three files into the game's Paks folder is a separate,
deliberate step (install_mod.py). The game folder is only read.
"""
import datetime
import glob
import hashlib
import json
import os
import re
import shutil
import sys

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(PROJ, "tools"))
import native_store as ns  # noqa: E402
import uasset_probe as up  # noqa: E402
from paths import GAME_PAKS  # noqa: E402

EXTRACT = os.path.join(PROJ, "runtime", "extract", "data")  # pristine ASF\Content\... from the current build
DIST = os.path.join(PROJ, "dist")
WORK = os.path.join(PROJ, "runtime", "build")
PAK_TEMPLATE = os.path.join(GAME_PAKS, "pakchunk1-WindowsNoEditor.pak")
MOUNT = "../../../"


def under(name, path):
    """Is `path` inside the top-level property `name`?"""
    return path == name or path.startswith(name + ".") or path.startswith(name + "[")


class Vanilla:
    """The game's own containers: where each package lives and what its record says."""

    def __init__(self, paks, work):
        self.work = work
        self.containers = sorted(glob.glob(os.path.join(paks, "pakchunk*-WindowsNoEditor.utoc")))
        if not self.containers:
            raise SystemExit("no pakchunk*-WindowsNoEditor.utoc under %s" % paks)
        self.by_path, self.bundles, self._headers, self._store = {}, {}, {}, {}
        for utoc in self.containers:
            for cid, kind, _size, path in ns.listing(utoc):
                if kind == "ExportBundleData":
                    low = path.lower().replace("\\", "/")
                    at = low.find("asf/content/")  # the listing shows "../../../ASF/Content/..."
                    if at >= 0:
                        self.by_path.setdefault(low[at:], (utoc, bytes.fromhex(cid)))
                    self.bundles[cid[:16]] = self.bundles.get(cid[:16], 0) + 1

    def locate(self, asset):
        r"""(container, chunk id) of the game's chunk for `asset`; `asset` is relative to ASF\Content."""
        key = "asf/content/" + asset.strip("/").lower() + ".uasset"
        if key not in self.by_path:
            raise SystemExit("%s: no package of that name in the game's containers" % asset)
        return self.by_path[key]

    def header(self, utoc):
        if utoc not in self._headers:
            self._headers[utoc] = ns.read_header(utoc, self.work)
        return self._headers[utoc]

    def entry(self, utoc, cid):
        """(package id, record) as the game keeps them for the package of chunk `cid`."""
        pid = int.from_bytes(cid[:8], "little")
        h = self.header(utoc)
        try:
            i = h["ids"].index(pid)
        except ValueError:
            raise SystemExit("%s: the game's header does not list package %016x" % (os.path.basename(utoc), pid))
        return pid, h["entries"][i]

    def store(self, utoc):
        if utoc not in self._store:
            self._store[utoc] = ns.store_entries(utoc)
        return self._store[utoc]

    def container_ids(self):
        return {self.header(u)["container_id"] for u in self.containers}


def offset_in_export(change, pkg):
    """Where the value sits in the export data as it was unpacked (the .uexp content)."""
    return change["span"]["start"] - pkg.total_header


def patched_chunk(game_chunk, pkg, changes):
    """The game's chunk with `changes` written in -> (bytes, {change: position in the chunk})."""
    body = bytes(pkg.stream[pkg.total_header:])
    lead = body[:32]
    where = None
    if lead:  # the export data is stored as it was unpacked: place the values by their offset ...
        found, base = [], game_chunk.find(lead)
        while base >= 0:
            found.append(base)
            base = game_chunk.find(lead, base + 1)
        fits = [b for b in found if all(
            b + offset_in_export(c, pkg) >= 0 and
            game_chunk[b + offset_in_export(c, pkg): b + offset_in_export(c, pkg) + len(c["old"])] == c["old"]
            for c in changes)]
        if len(fits) == 1:
            where = [fits[0] + offset_in_export(c, pkg) for c in changes]
    if where is None:  # ... otherwise by the value with its surroundings, found exactly once
        where = []
        for c in changes:
            off = offset_in_export(c, pkg)
            lo, hi = max(0, off - 16), min(len(body), off + len(c["old"]) + 16)
            context = body[lo:hi]
            if not context or game_chunk.count(context) != 1:
                raise SystemExit("%s: %s cannot be placed unambiguously in the game's chunk" % (
                    os.path.basename(pkg.path), c["path"]))
            where.append(game_chunk.find(context) + (off - lo))
    data = bytearray(game_chunk)
    for c, p in zip(changes, where):
        data[p:p + len(c["new"])] = c["new"]
    return bytes(data), where


def files_under(root):
    return {os.path.relpath(os.path.join(dp, f), root).replace("\\", "/").lower()
            for dp, _, fs in os.walk(root) for f in fs}


def find_payload(root, asset):
    """The unpacked file for `asset`. Retoc may strip leading folders, so match on path suffixes."""
    want = "asf/content/" + asset.lower() + ".uasset"
    hits = [p for p in files_under(root) if want.endswith(p) or p.endswith(want)]
    if len(hits) != 1:
        raise SystemExit("%s: expected exactly one unpacked payload, found %s" % (asset, sorted(hits)))
    return os.path.join(root, hits[0])


IMPORT_REF = re.compile(r"import:[A-Za-z0-9_']*")  # what a property points to in another package


def same_values(path_a, path_b):
    """Do two .uasset files hold the same properties? (class name, property list)

    A reference into another package is listed as "import:<what it points to>", and that can only be
    named when the containers holding those packages sit next to this one, so the name behind
    "import:" is not compared. Everything else must be equal, value for value.
    """
    cls_a, a = up.Package(path_a).main_props(data=True)
    cls_b, b = up.Package(path_b).main_props(data=True)
    norm = lambda props: [IMPORT_REF.sub("import:*", repr(p)) for p in props]  # noqa: E731
    return cls_a == cls_b and norm(a) == norm(b)


def build(spec_path, vanilla, work_root):
    with open(spec_path, encoding="utf-8") as f:
        spec = json.load(f)
    name = spec.get("name", "")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", name):
        raise SystemExit("%s: spec name must be ASCII letters, digits and _ (got %r)" % (spec_path, name))
    if not spec.get("edits"):
        raise SystemExit("%s: spec has no edits" % spec_path)

    work = os.path.join(work_root, name)
    shutil.rmtree(work, ignore_errors=True)
    stage = os.path.join(work, "stage")  # patched copies, for the read-back check
    pack = os.path.join(work, "pack")
    os.makedirs(os.path.join(pack, "chunks"))

    rows, chunks, entries, paths = [], {}, [], {}
    total_bytes = 0
    for edit in spec["edits"]:
        asset = edit["asset"].strip("/")
        parts = asset.split("/")
        src = os.path.join(EXTRACT, "ASF", "Content", *parts) + ".uasset"
        if not (os.path.exists(src) and os.path.exists(src[:-7] + ".uexp")):
            raise SystemExit("%s: not found under runtime\\extract\\data (is the path right?)" % asset)
        try:
            cls, changes = up.patch_file(src, edit["set"], os.path.join(stage, "ASF", "Content", *parts[:-1]))
        except ValueError as ex:
            raise SystemExit(ex)
        utoc, cid = vanilla.locate(asset)
        game_chunk = ns.read_chunk(utoc, cid, work)
        pid, record = vanilla.entry(utoc, cid)
        if record[0] != len(game_chunk) or vanilla.bundles.get(cid.hex()[:16]) != 1:
            raise SystemExit("%s: the game keeps this package in %d chunk(s) of %d byte(s) in all; cannot copy it whole" % (
                asset, vanilla.bundles.get(cid.hex()[:16], 0), record[0]))
        data, where = patched_chunk(game_chunk, up.Package(src), changes)
        moved = {p + j for c, p in zip(changes, where) for j in range(len(c["old"])) if c["old"][j] != c["new"][j]}
        if moved != {i for i, (x, y) in enumerate(zip(game_chunk, data)) if x != y} or len(data) != len(game_chunk):
            raise SystemExit("%s: the patched chunk differs from the game's chunk somewhere else" % asset)
        chunks[cid.hex()] = data
        paths[cid.hex()] = MOUNT + "ASF/Content/" + asset + ".uasset"
        entries.append((pid, record))
        total_bytes += len(moved)
        rows.append({"asset": asset, "class": cls, "changes": changes, "source": os.path.basename(utoc)[:-5],
                     "chunk": cid.hex(), "moved": sorted(moved)})
        print("  %-58s %s  %d value(s), %d byte(s) in the game's %d-byte chunk" % (
            asset[-58:], rows[-1]["source"], len(changes), len(moved), len(game_chunk)))

    entries.sort(key=lambda e: e[0])  # the game lists packages in ascending id order
    if len({e[0] for e in entries}) != len(entries):
        raise SystemExit("%s: one asset is listed twice in the spec" % name)
    container_id = int.from_bytes(hashlib.blake2b(name.encode(), digest_size=8).digest(), "little") or 1
    if container_id in vanilla.container_ids():
        raise SystemExit("%s: container id collides with a container of the game" % name)
    header_cid = ns.header_chunk_id(container_id)
    header = ns.header_bytes(container_id, entries)
    ns.parse_header(header)
    chunks[header_cid.hex()] = header

    for cid_hex, data in chunks.items():
        with open(os.path.join(pack, "chunks", cid_hex), "wb") as f:
            f.write(data)
    with open(os.path.join(pack, "manifest.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"chunk_paths": paths, "version": "PartitionSize", "mount_point": MOUNT}, f, indent=2)

    out_dir = os.path.join(DIST, name)
    os.makedirs(out_dir, exist_ok=True)
    utoc = os.path.join(out_dir, name + "_P.utoc")
    for ext in ("pak", "utoc", "ucas"):  # a rebuild replaces the previous files of this mod only
        if os.path.exists(os.path.join(out_dir, name + "_P." + ext)):
            os.remove(os.path.join(out_dir, name + "_P." + ext))
    ns.retoc("pack-raw", pack, utoc)
    with open(PAK_TEMPLATE, "rb") as f:
        shutil.copyfileobj(f, open(os.path.join(out_dir, name + "_P.pak"), "wb"))
    for ext in ("pak", "utoc", "ucas"):
        if not os.path.exists(os.path.join(out_dir, name + "_P." + ext)):
            raise SystemExit("packaging did not produce %s_P.%s" % (name, ext))
    if "verified" not in ns.retoc("verify", utoc):
        raise SystemExit("retoc verify did not report 'verified'")

    # 5a. read back from the packed container
    packed = ns.toc_chunk_ids(utoc)
    if sorted(c.hex() for c in packed) != sorted(chunks):
        raise SystemExit("%s: the packed container does not hold exactly the chunks that were built" % name)
    for cid in packed:
        if ns.read_chunk(utoc, cid, work) != chunks[cid.hex()]:
            raise SystemExit("%s: chunk %s came back different from the packed container" % (name, cid.hex()))
    # 5b. the package records as retoc reads them, packed container against the game's container
    store = ns.store_entries(utoc)
    if set(store) != set(paths):
        raise SystemExit("%s: retoc does not see the %d package(s) in the packed container" % (name, len(paths)))
    for row in rows:
        if store[row["chunk"]] != vanilla.store(os.path.join(GAME_PAKS, row["source"] + ".utoc"))[row["chunk"]]:
            raise SystemExit("%s: retoc reads a different package record for %s than from the game's container" % (
                name, row["asset"]))
    # 5c. convert back to .uasset/.uexp with retoc's to-legacy, the route the pristine extract took,
    #     and compare with the patched copy.  to-legacy reads a folder of containers and needs the
    #     game's name table (global.*) next to the package, so a scratch folder gets a copy of this
    #     package and of those two small files; the game folder itself is not touched.
    paks = os.path.join(work, "paks")
    os.makedirs(paks)
    for f in [name + "_P." + ext for ext in ("pak", "utoc", "ucas")] + ["global.utoc", "global.ucas"]:
        shutil.copy2(os.path.join(out_dir if f.startswith(name) else GAME_PAKS, f), paks)
    unpacked = os.path.join(work, "unpacked")
    report = ns.retoc("to-legacy", paks, unpacked, "--version", "UE4_27", "--no-shaders", "--no-script-objects")
    count = re.search(r"Extracted (\d+) \((\d+) failed\) legacy assets", report)
    if not count or int(count.group(2)) or int(count.group(1)) != len(rows):
        raise SystemExit("%s: retoc could not convert the package back into assets (%s)" % (
            name, count.group(0) if count else report.strip()[-200:]))
    for row in rows:
        got = find_payload(unpacked, row["asset"])
        if not same_values(got, find_payload(stage, row["asset"])):
            raise SystemExit("%s: after converting the packed package back %s does not hold the patched values" % (
                name, row["asset"]))
        if same_values(got, os.path.join(EXTRACT, "ASF", "Content", *row["asset"].split("/")) + ".uasset"):
            raise SystemExit("%s: %s came back identical to vanilla" % (name, row["asset"]))

    n_values = sum(len(r["changes"]) for r in rows)
    lines = ["# %s — %s" % (name, spec.get("title", "")), "",
             "生成：%s · 依据游戏 build 21779086 的原版数据块 · 规格：`specs\\%s.json`" % (
                 datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), name)]
    if spec.get("note"):
        lines += ["", spec["note"]]
    lines += ["", "## 改了什么", "", "| 资产 | 属性 | 原版 | 改为 |", "| --- | --- | --- | --- |"]
    for row in rows:
        for c in row["changes"]:
            lines.append("| `%s` | `%s` | %s | %s |" % (
                row["asset"].split("/")[-1], c["path"], up.fmt(c["old_value"]), up.fmt(c["new_value"])))
    lines += [
        "", "## 安装", "",
        "把本文件夹里 `%s_P.pak`、`%s_P.utoc`、`%s_P.ucas` 三个文件一起放进（没有就新建这个文件夹）：" % (name, name, name),
        "", "    %s\\%s\\" % (GAME_PAKS, name), "",
        "Nexus 上的作者普遍建议：装好或撤掉模组后，从奥塔哥（基地）的存档载入。", "",
        "## 卸载", "", "删除上面那个 `%s` 文件夹即可。游戏本体的文件没有任何改动。" % name, "",
        "## 做法与验证记录", "",
        "做法：不重新编码任何资产。直接取游戏自己的数据块，只把要改的数值那几个字节换掉；目录头按游戏自己的排法写，"
        "每个包的记录和导入表原样取自游戏所在的容器。",
        "",
        "1. %d 个资产、%d 个数值、共 %d 个字节：每个数据块和游戏原版逐字节比较，只有这些字节不同，位置都已核对过原值。" % (
            len(rows), n_values, total_bytes),
        "2. `retoc verify`：%s_P.utoc verified。" % name,
        "3. 从打好的包里读回：数据块和目录头与写入前逐字节一致。",
        "4. retoc 读出的包记录，与它从游戏原版容器里读出的同一包完全一致。",
        "5. retoc 把包转回 .uasset/.uexp（原版提取走的是同一条路；旁边放上游戏的名字表），重新解析：属性与改值后的副本逐项一致（指向别的包的引用只比结构不比名字，因为那要旁边放着全部原版容器才解析得出），且不等于原版。",
        "6. **进游戏验证：** 这个文件是打包时生成的。有没有带本包进过游戏，以项目 `PROJECT.md` 的验收表为准；"
        "那里没写通过之前，这个模组不算完成。", ""]
    with open(os.path.join(out_dir, "CHANGES.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines))
    shutil.rmtree(work, ignore_errors=True)
    print("built %s: %d asset(s), %d value(s), %d byte(s) changed; package read back and verified" % (
        name, len(rows), n_values, total_bytes))
    return {"name": name, "assets": len(rows), "values": n_values, "bytes": total_bytes,
            "touched": {r["asset"] for r in rows}}


def main():
    sys.stdout.reconfigure(encoding="gbk", errors="replace")
    if len(sys.argv) < 2:
        raise SystemExit(__doc__.strip().splitlines()[0] + "\nusage: build_mod.py <spec.json | specs folder> [more...]")
    specs = []
    for arg in sys.argv[1:]:  # a folder means every spec inside it
        if os.path.isdir(arg):
            specs += [os.path.join(arg, f) for f in sorted(os.listdir(arg)) if f.endswith(".json")]
        else:
            specs.append(arg)
    if not specs:
        raise SystemExit("no spec files found")
    work_root = os.path.join(WORK, datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
    os.makedirs(work_root, exist_ok=True)
    try:
        vanilla = Vanilla(GAME_PAKS, work_root)
        print("game containers read: %d, packages: %s" % (len(vanilla.containers), "{:,}".format(len(vanilla.by_path))))
        results = [build(p, vanilla, work_root) for p in specs]
    finally:
        shutil.rmtree(work_root, ignore_errors=True)
    owner = {}
    for r in results:  # two mods on one asset: the later package wins and the other's values are lost
        for a in r["touched"]:
            owner.setdefault(a, []).append(r["name"])
    for a, names in sorted(owner.items()):
        if len(names) > 1:
            print("NOTE %s is changed by %s; installed together, only the package loaded last takes effect" % (
                a, ", ".join(names)))
    print("built %d package(s): %s" % (len(results), ", ".join(r["name"] for r in results)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
