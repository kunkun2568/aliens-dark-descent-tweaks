#!/usr/bin/env python3
r"""Read and write container headers the way this game build writes them.

Every IoStore container of the game (UE 4.27, build 21779086) holds a ContainerHeader chunk that
says which packages it stores and what each of them imports. The layout is the "Initial" container
header of that engine generation (it is also how retoc 0.1.5 reads it, retoc/src/container_header.rs):

    u64 containerId
    u32 N                                  number of packages
    i32 0                                  name buffer (empty)
    i32 8, u32 0xC1640000, u32 0            name hash buffer
    i32 N, u64 packageIds[N]               ascending
    i32 bufferSize,                        then one block:
        entry[N], 32 bytes each:
            u64 bundleSize                 bytes of the package's export bundle chunk
            i32 exportCount
            i32 bundleCount
            u32 loadOrder
            u32 0
            u32 importCount
            u32 importOffset               from this field to the package's ids in the arrays below
        u64 imports[sum of importCount]    in package order
    u32 0                                  culture map (empty)
    u32 0                                  package redirects (none)

`native_store_selftest.py` shows that the 16 containers of the game parse and come back byte for
byte. Retoc's own writer (to-zen) is not used: it stores a bundle size of 0 and a bundle count of 2
for every package, which is not what the game stores, and packages made that way were not loaded.

Reading is done with retoc (`list` for the directory index, `get` for a chunk); the game folder is
only ever read.
"""
import os
import re
import struct
import subprocess

from paths import RETOC

NAME_HASH_BUFFER = struct.pack("<II", 0xC1640000, 0)
BUNDLE, HEADER = 2, 10  # last byte of a chunk id: ExportBundleData, ContainerHeader
ENTRY = struct.Struct("<QiiIIII")  # bundleSize, exportCount, bundleCount, loadOrder, 0, importCount, importOffset
TOC_IDS_AT = 0x90
TOC_VERSION = 3  # the game's .utoc files are version 3 ("PartitionSize" in retoc's manifest)
LIST_LINE = re.compile(r"^\S+\s+([0-9a-f]{24})\s+(?:\S+\s+)?([A-Za-z]+)\s+(\d+)(?:\s+(.*))?$")


class StoreError(Exception):
    pass


def retoc(*args):
    r = subprocess.run([RETOC, *args], capture_output=True)
    out = (r.stdout + r.stderr).decode("utf-8", "replace")
    if r.returncode != 0:
        raise StoreError("retoc %s failed (exit %s):\n%s" % (args[0], r.returncode, out[-600:]))
    return out


def chunk_type(cid):
    return cid[11] & 0x1F


def toc_chunk_ids(utoc):
    """The 12-byte chunk ids of a container, in .utoc order."""
    with open(utoc, "rb") as f:
        b = f.read()
    if b[:16] != b"-==--==--==--==-" or int.from_bytes(b[0x10:0x14], "little") != TOC_VERSION:
        raise StoreError("%s: not a version %d IoStore table" % (os.path.basename(utoc), TOC_VERSION))
    if int.from_bytes(b[0x14:0x18], "little") != TOC_IDS_AT:
        raise StoreError("%s: unexpected table header size" % os.path.basename(utoc))
    n = int.from_bytes(b[0x18:0x1C], "little")
    return [b[TOC_IDS_AT + 12 * i: TOC_IDS_AT + 12 * (i + 1)] for i in range(n)]


def read_chunk(src, cid, work):
    """Bytes of one chunk. `src` is a .utoc path or the Paks folder; `work` a scratch folder."""
    out = os.path.join(work, "chunk.bin")
    if os.path.exists(out):
        os.remove(out)
    retoc("get", src, cid.hex(), out)
    with open(out, "rb") as f:
        data = f.read()
    os.remove(out)
    return data


def import_offset(index, rows, total=None):
    """Where row `index` points to its import ids: the distance from that field to the ids.

    Rows are 32 bytes, the ids of all packages follow them in order, and the field sits 24 bytes
    into its row. `total` is the number of rows when `rows` only holds those before `index`.
    """
    before = sum(len(r[5]) for r in rows[:index])
    return ENTRY.size * ((total if total is not None else len(rows)) - index) + 8 * before - 24


def entries_bytes(rows):
    """The block after the package ids; `rows` are the records of parse_header(), in package order."""
    out = []
    for i, r in enumerate(rows):
        imports = r[5]
        at = import_offset(i, rows) if imports else 0
        out.append(ENTRY.pack(r[0], r[1], r[2], r[3], 0, len(imports), at))
    out += [struct.pack("<%dQ" % len(r[5]), *r[5]) for r in rows]
    return b"".join(out)


def parse_header(data):
    """Split a ContainerHeader chunk. Raises StoreError on anything that is not the layout above."""
    if len(data) < 28:
        raise StoreError("container header too short (%d bytes)" % len(data))

    def take(pos):
        (n,) = struct.unpack_from("<i", data, pos)
        if n < 0 or pos + 4 + n > len(data):
            raise StoreError("container header is cut off (%d bytes long)" % len(data))
        return data[pos + 4:pos + 4 + n], pos + 4 + n

    cid, n = struct.unpack_from("<QI", data, 0)
    names, pos = take(12)
    hashes, pos = take(pos)
    if names or hashes != NAME_HASH_BUFFER:
        raise StoreError("not a container header of this game (name buffers differ)")
    (num_ids,) = struct.unpack_from("<i", data, pos)
    pos += 4
    ids = list(struct.unpack_from("<%dQ" % max(num_ids, 0), data, pos))
    pos += 8 * max(num_ids, 0)
    block, pos = take(pos)
    if num_ids != n or n < 0 or len(block) < ENTRY.size * n:
        raise StoreError("container header counts do not line up (%d packages, %d ids)" % (n, num_ids))
    entries, at = [], ENTRY.size * n
    for i in range(n):
        size, exports, bundles, order, pad, num, off = ENTRY.unpack_from(block, ENTRY.size * i)
        imports = list(struct.unpack_from("<%dQ" % num, block, at)) if num else []
        at += 8 * num
        if pad or at > len(block):
            raise StoreError("package %d of %d: its record does not follow the layout the game writes" % (i, n))
        entries.append((size, exports, bundles, order, 0, imports))
        if off != (import_offset(i, entries, n) if num else 0):
            raise StoreError("package %d of %d: import offset is %d, the game's layout gives %d" % (
                i, n, off, import_offset(i, entries, n)))
    culture, redirects = struct.unpack_from("<II", data, pos)
    if at != len(block) or pos + 8 != len(data) or culture or redirects:
        raise StoreError("container header is %d bytes long, the layout accounts for %d (culture map %d, redirects %d)" % (
            len(data), pos + 8, culture, redirects))
    if ids != sorted(ids):
        raise StoreError("package ids are not in ascending order")
    return {"container_id": cid, "ids": ids, "entries": entries}


def header_bytes(container_id, entries):
    """A ContainerHeader chunk for `entries` = [(packageId, record)], ascending by package id.

    A record is the 6-tuple parse_header() returns: bundle size, export count, bundle count, load
    order, 0, import ids. Those are what the game keeps for the package; only the import offsets are
    worked out here, because they depend on which packages share the container.
    """
    ids = [e[0] for e in entries]
    if ids != sorted(ids) or len(set(ids)) != len(ids):
        raise StoreError("packages must be listed once each, in ascending id order")
    block = entries_bytes([e[1] for e in entries])
    out = [struct.pack("<QIi", container_id, len(entries), 0), struct.pack("<i", 8), NAME_HASH_BUFFER,
           struct.pack("<i", len(ids))]
    out += [struct.pack("<Q", i) for i in ids]
    out += [struct.pack("<i", len(block)), block, b"\x00" * 8]
    return b"".join(out)


def header_chunk_id(container_id):
    return struct.pack("<Q", container_id) + b"\x00\x00\x00" + bytes([HEADER])


def header_id_in(utoc):
    found = [c for c in toc_chunk_ids(utoc) if chunk_type(c) == HEADER]
    if len(found) != 1:
        raise StoreError("%s: expected one container header chunk, found %d" % (os.path.basename(utoc), len(found)))
    return found[0]


def read_header(utoc, work):
    data = read_chunk(utoc, header_id_in(utoc), work)
    parsed = parse_header(data)
    if parsed["container_id"] != int.from_bytes(header_id_in(utoc)[:8], "little"):
        raise StoreError("%s: the header chunk id does not name the container id inside it" % os.path.basename(utoc))
    return parsed


def listing(utoc):
    """The directory index of a container: [(chunk id hex, type name, size, path or '')]."""
    rows = []
    for line in retoc("list", "--package", "--path", "--size", utoc).splitlines():
        m = LIST_LINE.match(line.rstrip())
        if m:
            rows.append((m.group(1), m.group(2), int(m.group(3)), m.group(4) or ""))
    if not rows:
        raise StoreError("%s: retoc listed nothing" % os.path.basename(utoc))
    return rows


def store_entries(utoc):
    """retoc's reading of the package records: {chunk id hex: record text}."""
    out = {}
    for line in retoc("list", "--store", utoc).splitlines():
        parts = line.split(None, 3)
        if len(parts) == 4 and parts[2] == "ExportBundleData":
            out[parts[1]] = parts[3]
    return out
