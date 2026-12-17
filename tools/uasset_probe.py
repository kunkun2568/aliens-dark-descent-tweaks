#!/usr/bin/env python3
"""Probe for the legacy .uasset/.uexp packages that `retoc to-legacy` writes.

The reading modes never write anything. `set` patches values in place (same type, same byte
length) and writes the patched copy to another directory; the input file is never modified,
and `set` refuses to write onto its own input. Keep the pristine extract separate from staging.

Usage:
    uasset_probe.py dump  <file.uasset> [--all]
    uasset_probe.py names <file.uasset>
    uasset_probe.py batch <dir> [--pattern TEXT] [--limit N] [--top N]
    uasset_probe.py table <dir> [--pattern TEXT] [--props A,B,C]
    uasset_probe.py values <dir>            every value `set` can change, as tab-separated lines
    uasset_probe.py set   <file.uasset> --out-dir DIR --set Path=Value [--set ...]
                           paths: Name, Parent.Child, Range.Lower, Array[2], Array[0].X
"""
import argparse
import collections
import os
import struct
import sys

PKG_TAG = 0x9E2A83C1
# `retoc to-legacy` writes its own legacy variant for this game: an empty custom-version
# array, the package name where a folder name would be, and 28/104-byte import/export tables.
IMPORT_SIZE = 28
EXPORT_SIZE = 104
INT_TYPES = {
    "IntProperty": "<i", "Int64Property": "<q", "Int16Property": "<h", "Int8Property": "<b",
    "UInt32Property": "<I", "UInt64Property": "<Q", "UInt16Property": "<H", "UInt8Property": "<B",
}
KNOWN_TYPES = set(INT_TYPES) | {
    "FloatProperty", "DoubleProperty", "ByteProperty", "EnumProperty", "BoolProperty", "NameProperty",
    "StrProperty", "TextProperty", "ObjectProperty", "SoftObjectProperty", "WeakObjectProperty",
    "LazyObjectProperty", "AssetObjectProperty", "InterfaceProperty", "ArrayProperty", "SetProperty",
    "StructProperty", "MapProperty", "DelegateProperty", "MulticastDelegateProperty", "MulticastInlineDelegateProperty",
}
# structs with a native (untagged) serializer and a fixed size in UE 4.27
NATIVE_FIXED = {"Vector2D": 8, "Vector": 12, "Rotator": 12, "Color": 4, "LinearColor": 16, "Guid": 16,
                "IntPoint": 8, "FloatRange": 10, "Int32Range": 10, "FloatRangeBound": 5, "Int32RangeBound": 5,
                "DateTime": 8, "Timespan": 8, "FrameNumber": 4, "Vector4": 16, "Quat": 16}
TYPE_OF_FMT = {v: k for k, v in INT_TYPES.items()}
TYPE_OF_FMT["<f"] = "FloatProperty"
TYPE_OF_FMT["<d"] = "DoubleProperty"


class Reader:
    def __init__(self, data, pos=0):
        self.d = data
        self.p = pos

    def raw(self, n):
        b = self.d[self.p:self.p + n]
        self.p += n
        return b

    def unpack(self, fmt):
        v = struct.unpack_from(fmt, self.d, self.p)[0]
        self.p += struct.calcsize(fmt)
        return v

    def i32(self):
        return self.unpack("<i")

    def fstring(self):
        n = self.i32()
        if n == 0:
            return ""
        if n > 0:
            return self.raw(n)[:-1].decode("utf-8", "replace")
        return self.raw(-2 * n)[:-2].decode("utf-16-le", "replace")


class ParseError(Exception):
    pass


def r6(v):
    return round(v, 6)


class Package:
    def __init__(self, path):
        self.path = path
        self.uasset = open(path, "rb").read()
        uexp = path[:-7] + ".uexp"
        self.uexp = open(uexp, "rb").read() if os.path.exists(uexp) else b""
        self._summary()
        self.names = self._names()
        self.imports = self._table(self.import_offset, self.import_count, IMPORT_SIZE, self._import)
        self.exports = self._table(self.export_offset, self.export_count, EXPORT_SIZE, self._export)
        # export offsets are relative to header + body; the body ends with the package tag
        self.stream = self.uasset[:self.total_header] + (self.uexp[:-4] if len(self.uexp) >= 4 else b"")
        self.spans = []  # where each decodable value of the export being parsed lives in `stream`
        self._path = []  # property names above the value being parsed

    def _span(self, path, typ, start, size, **extra):
        self.spans.append(dict(path=path, type=typ, start=start, size=size, **extra))

    # ---- header ---------------------------------------------------------------
    def _summary(self):
        r = Reader(self.uasset)
        if r.unpack("<I") != PKG_TAG:  # unsigned compare: the tag's top bit is set
            raise ParseError("not a legacy package (bad tag)")
        if r.i32() != -4:
            r.i32()
        self.ver4 = r.i32()
        if self.ver4 >= 8:
            r.i32()
        r.i32()
        r.raw(r.i32() * 20)
        self.total_header = r.i32()
        self.package_name = r.fstring()
        if not self.package_name.startswith("/") or not 0 < self.total_header <= len(self.uasset):
            raise ParseError("unrecognised summary layout")
        r.i32()
        self.name_count, self.name_offset = r.i32(), r.i32()
        r.i32()
        r.i32()
        self.export_count, self.export_offset = r.i32(), r.i32()
        self.import_count, self.import_offset = r.i32(), r.i32()
        tables = sorted([(self.export_offset, self.export_count * EXPORT_SIZE),
                         (self.import_offset, self.import_count * IMPORT_SIZE)])
        for (o1, s1), (o2, _) in zip(tables, tables[1:]):
            if o1 + s1 != o2:
                raise ParseError("table layout mismatch")
        if tables and not self.name_offset < tables[0][0] < tables[-1][0] + tables[-1][1] <= self.total_header:
            raise ParseError("tables outside header")

    def _names(self):
        r = Reader(self.uasset, self.name_offset)
        out = []
        for _ in range(self.name_count):
            out.append(r.fstring())
            r.raw(4)  # two uint16 name hashes
        return out

    def _table(self, off, count, size, fn):
        return [fn(Reader(self.uasset, off + i * size)) for i in range(count)]

    @staticmethod
    def _import(r):
        cp, _, cn, _, outer, on, _ = [r.i32() for _ in range(7)]
        return {"class_pkg": cp, "class": cn, "outer": outer, "name": on}

    @staticmethod
    def _export(r):
        cls, sup, tpl, outer = r.i32(), r.i32(), r.i32(), r.i32()
        name, num, flags = r.i32(), r.i32(), r.i32()
        size, off = r.unpack("<q"), r.unpack("<q")
        r.raw(4 * 3)  # bForcedExport, bNotForClient, bNotForServer
        r.raw(16)     # PackageGuid
        r.i32()
        r.i32()
        is_asset = r.i32()
        return {"class": cls, "super": sup, "outer": outer, "name": name, "num": num, "flags": flags,
                "size": size, "off": off, "is_asset": bool(is_asset)}

    # ---- helpers --------------------------------------------------------------
    def fname(self, r):
        i, n = r.i32(), r.i32()
        base = self.names[i] if 0 <= i < len(self.names) else "<bad %d>" % i
        return base if n == 0 else "%s_%d" % (base, n - 1)

    def ref(self, idx):
        if idx == 0:
            return None
        if idx < 0:
            return "import:" + self.names[self.imports[-idx - 1]["name"]]
        return "export:" + self.names[self.exports[idx - 1]["name"]]

    def class_of(self, e):
        c = e["class"]
        if c > 0:
            return self.names[self.exports[c - 1]["name"]]
        if c < 0:
            return self.names[self.imports[-c - 1]["name"]]
        return "Class"

    def main_export(self):
        return next((e for e in self.exports if e["is_asset"]), None) or \
            max(self.exports, key=lambda e: e["size"]) if self.exports else None

    def data_export(self):
        """The export that holds an asset's values: the main one; for a Blueprint the default object
        of the class it generates (the Blueprint object itself carries only metadata, and in some
        assets it is not even stored, which leaves a function as the largest export)."""
        e = self.main_export()
        if e is None or self.class_of(e) not in ("Blueprint", "Function"):
            return e
        cdos = [x for x in self.exports if self.is_cdo(x)]
        return cdos[0] if len(cdos) == 1 else e

    def is_cdo(self, e):
        """Is this export the default object of a Blueprint-generated class?"""
        c = e["class"]
        return 0 < c <= len(self.exports) and self.names[e["name"]].startswith("Default__") \
            and self.class_of(self.exports[c - 1]) == "BlueprintGeneratedClass"

    # ---- tagged properties ----------------------------------------------------
    def next_tag_ok(self, pos):
        """Loose look-ahead: does a property tag (or the None terminator) start at pos?"""
        if pos + 8 > len(self.stream):
            return False
        i, n = struct.unpack_from("<ii", self.stream, pos)
        if not 0 <= i < len(self.names) or n != 0:
            return False
        if self.names[i] == "None":
            return True
        if pos + 16 > len(self.stream):
            return False
        t = struct.unpack_from("<i", self.stream, pos + 8)[0]
        return 0 <= t < len(self.names) and self.names[t] in KNOWN_TYPES

    def props(self, r, end, depth=0, tolerant=False, tail=True):
        """Tagged property list up to `end`. `tail=False`: the list is one of several that follow
        each other (table rows), so nothing may be assumed about what comes after its None."""
        if depth > 10:
            raise ParseError("too deep")
        out = []
        while r.p < end:
            name = self.fname(r)
            if name == "None":
                break
            typ = self.fname(r)
            if typ not in KNOWN_TYPES:
                raise ParseError("unknown property type %r for %r" % (typ, name))
            size = r.i32()
            if r.i32():
                r.i32()
            struct_name = enum_name = inner = bool_val = bool_off = None
            if typ == "StructProperty":
                struct_name = self.fname(r)
                r.raw(16)  # StructGuid, always present at this package version
            elif typ == "EnumProperty":
                enum_name = self.fname(r)
            elif typ == "ByteProperty" and size == 8:
                # an enum byte is stored as a name and its tag carries the enum's name; a plain byte
                # (size 1) has neither
                enum_name = self.fname(r)
            elif typ in ("ArrayProperty", "SetProperty"):
                inner = self.fname(r)
            elif typ == "MapProperty":
                inner = (self.fname(r), self.fname(r))  # key type, value type
            elif typ == "BoolProperty":
                bool_off = r.p
                bool_val = r.raw(1)[0]  # single byte in the tag, not a True/False name
            if r.raw(1)[0]:
                r.raw(16)
            val_start = r.p
            val = None
            if name == "UberGraphFrame" and typ == "StructProperty":
                size, val = 0, "<not stored>"  # the tag claims 8 bytes but a cooked package writes none
            vend = val_start + size
            if vend > end:
                raise ParseError("value overruns parent")
            vstart = None
            # the exact layout is tried first; if its value does not land on the declared size,
            # retry past a run of zero bytes in case the tag carried more than it should have
            starts = [val_start]
            if typ == "StructProperty":
                for k in range(1, 18):
                    if val_start + k <= end and not any(self.stream[val_start:val_start + k]):
                        starts.append(val_start + k)
            for start in ([] if val is not None else starts):
                r.p = start
                mark = len(self.spans)
                self._path.append(name)
                try:
                    cand = self.value(r, typ, start + size, struct_name, enum_name, inner, bool_val, depth)
                    fits = r.p == start + size and (self.next_tag_ok(start + size) or
                                                    (start == starts[0] and typ != "StructProperty"))
                except (ParseError, struct.error, IndexError, UnicodeDecodeError):
                    fits = False
                finally:
                    self._path.pop()
                if not fits:
                    del self.spans[mark:]  # a rejected reading must not leave locations behind
                    continue
                val, vend, vstart = cand, start + size, start
                break
            if val is None:
                val = "<undecoded %d bytes>" % size
                vend = val_start + size
            elif typ == "BoolProperty" and bool_off is not None:
                self._span(".".join(self._path + [name]), typ, bool_off, 1)
            elif typ not in ("StructProperty", "MapProperty"):  # a struct's own members record themselves
                self._span(".".join(self._path + [name]), typ, vstart, size,
                           struct=struct_name, enum=enum_name, inner=inner)
            r.p = vend
            out.append((name, typ, val))
        rest = end - r.p
        # UObject::Serialize ends with a 4-byte "bSerializeGuid" flag after the property list
        if tail and (rest not in (0, 4) or (rest == 4 and any(r.d[end - 4:end]))):
            if tolerant:  # top level: keep what was read and flag the remainder
                out.append(("<trailing bytes>", "raw", rest))
            else:
                raise ParseError("trailing bytes after None")
        return out

    def value(self, r, typ, end, struct_name, enum_name, inner, bool_val, depth):
        if typ == "FloatProperty":
            return r6(r.unpack("<f"))
        if typ == "DoubleProperty":
            return r6(r.unpack("<d"))
        if typ in INT_TYPES:
            return r.unpack(INT_TYPES[typ])
        if typ == "ByteProperty":
            return self.fname(r) if enum_name and enum_name != "None" else r.unpack("<B")
        if typ == "EnumProperty":
            return self.fname(r)
        if typ == "BoolProperty":
            return bool(bool_val)
        if typ == "NameProperty":
            return self.fname(r)
        if typ == "StrProperty":
            return r.fstring()
        if typ == "TextProperty":
            return self.text(r, end)
        if typ in ("ObjectProperty", "WeakObjectProperty", "InterfaceProperty"):
            return self.ref(r.i32())
        if typ in ("SoftObjectProperty", "SoftClassProperty", "AssetObjectProperty", "LazyObjectProperty"):
            return self.soft(r)
        if typ == "StructProperty":
            return self.struct_(r, end, struct_name, depth)
        if typ == "ArrayProperty":
            return self.array(r, end, inner, depth)
        if typ == "MapProperty":
            return self.map_(r, end, inner[0], inner[1], depth)
        return "<%s %d bytes>" % (typ, end - r.p)

    def soft(self, r):
        """FSoftObjectPath: an object path name plus a sub-object path, which is nearly always empty."""
        path = self.fname(r)
        sub = r.fstring()
        return path + (":" + sub if sub else "")

    def map_(self, r, end, key_type, value_type, depth):
        """TMap: two counts (keys to remove, keys), then key and value back to back."""
        r.i32()
        pre = ".".join(self._path)
        out = {}
        for _ in range(r.i32()):
            if key_type == "StructProperty":
                # a struct key (a gameplay tag) is a bare property list ending in its own None
                saved, self.spans = self.spans, []
                try:
                    key_props = self.props(r, end, depth + 1, tail=False)
                finally:
                    self.spans = saved
                key = next((v for n, _, v in key_props if n == "TagName"), None) or \
                    next((v for _, _, v in key_props if isinstance(v, str)), str(key_props))
            else:
                key = self.map_item(r, key_type)
            label = key.rsplit(".", 1)[-1].split(":")[0] if isinstance(key, str) else str(key)
            while label in out:  # an enum key whose value no longer exists is stored as the enum's own name
                label += "'"
            at = r.p
            val = self.map_item(r, value_type)
            if value_type in EDITABLE:
                self._span("%s[%s]" % (pre, label), value_type, at, r.p - at)
            out[label] = val
        if r.p != end:
            raise ParseError("map entries do not fill the property")
        return out

    def map_item(self, r, typ):
        if typ in ("SoftObjectProperty", "SoftClassProperty"):
            return self.soft(r)
        if typ in ("NameProperty", "EnumProperty"):
            return self.fname(r)
        if typ in INT_TYPES:
            return r.unpack(INT_TYPES[typ])
        if typ == "FloatProperty":
            return r6(r.unpack("<f"))
        if typ == "DoubleProperty":
            return r6(r.unpack("<d"))
        if typ in ("ObjectProperty", "WeakObjectProperty"):
            return self.ref(r.i32())
        raise ParseError("map items of type %s are not supported" % typ)

    def text(self, r, end):
        flags = r.i32()
        if flags & 0x1F == 0:
            return ""
        hist = r.i32()
        if hist not in (0, 1):
            raise ParseError("text history %d" % hist)
        ns = r.fstring()
        if end - r.p < 8:  # name-made texts carry only the namespace/key
            return ns
        key, src = r.fstring(), r.fstring()
        return src if ns == "" else "%s (%s)" % (src, ns)

    def struct_(self, r, end, name, depth):
        n = end - r.p
        if name in NATIVE_FIXED:
            if NATIVE_FIXED[name] != n:
                raise ParseError("%s size %d" % (name, n))
            f = r.unpack
            pre = ".".join(self._path)

            def member(label, fmt):
                at = r.p
                v = f(fmt)
                self._span(pre + "." + label, TYPE_OF_FMT[fmt], at, struct.calcsize(fmt))
                return r6(v) if fmt in ("<f", "<d") else v

            if name == "Vector2D":
                return (member("X", "<f"), member("Y", "<f"))
            if name in ("Vector", "Rotator"):
                return tuple(member(ax, "<f") for ax in "XYZ")
            if name in ("Vector4", "LinearColor", "Quat"):
                return tuple(member(ax, "<f") for ax in ("X", "Y", "Z", "W"))
            if name == "Color":
                return {k: member(k, "<B") for k in "BGRA"}
            if name == "Guid":
                return r.raw(16).hex()
            if name == "IntPoint":
                return (member("X", "<i"), member("Y", "<i"))
            if name in ("FloatRange", "Int32Range"):
                fmt = "<f" if name == "FloatRange" else "<i"
                return tuple((r.unpack("<B"), member(bound, fmt)) for bound in ("Lower", "Upper"))
            if name in ("DateTime", "Timespan"):
                return r.unpack("<q")
            return r.i32()
        if name == "GameplayTagContainer":
            return [self.fname(r) for _ in range(r.i32())]
        # a struct written as nested tagged properties ends with its own None
        mark = len(self.spans)
        try:
            return self.props(r, end, depth + 1)
        except ParseError:
            del self.spans[mark:]
            if n == 8:  # e.g. PrimaryAssetType / GameplayTag stored as a bare name
                r.p = end - 8
                self._span(".".join(self._path + ["Value"]), "NameProperty", end - 8, 8)
                return self.fname(r)
            if n == 4:
                r.p = end - 4
                self._span(".".join(self._path + ["Value"]), "IntProperty", end - 4, 4)
                return r.unpack("<i")
            raise

    def array(self, r, end, inner, depth):
        n = r.i32()
        pre = ".".join(self._path)
        name = self._path[-1]  # a struct element replaces this one path segment by "name[i]"
        if inner == "ByteProperty":
            at = r.p
            data = r.raw(n)
            self._span(pre, "Bytes", at, n)
            return list(data)
        out = []
        for i in range(n):
            label = "%s[%d]" % (pre, i)
            if inner == "BoolProperty":
                r.i32()
                at = r.p
                v = bool(r.unpack("<B"))
                self._span(label, inner, at, 1)
                out.append(v)
            elif inner == "StructProperty":
                bound = self.struct_array_tag(r, end) if i == 0 else bound
                self._path[-1] = "%s[%d]" % (name, i)
                try:
                    out.append(self.props(r, bound, depth + 1, tail=False))
                finally:
                    self._path[-1] = name
                if i == n - 1 and r.p != bound:
                    raise ParseError("struct array does not fill its tag")
            elif inner in NATIVE_FIXED:
                self._path[-1] = "%s[%d]" % (name, i)
                try:
                    out.append(self.struct_(r, r.p + NATIVE_FIXED[inner], inner, depth))
                finally:
                    self._path[-1] = name
            elif inner in INT_TYPES or inner in ("FloatProperty", "DoubleProperty"):
                at = r.p
                v = self.value(r, inner, end, None, None, None, None, depth)
                self._span(label, inner, at, r.p - at)
                out.append(v)
            else:
                out.append(self.value(r, inner, end, None, None, None, None, depth))
        return out

    def struct_array_tag(self, r, end):
        """An array of tagged structs starts with a single property tag for all of its elements;
        its size covers every element, and each element is a property list ending in its own None."""
        if self.fname(r) != self._path[-1] or self.fname(r) != "StructProperty":
            raise ParseError("struct array does not start with a struct tag")
        size, idx = r.i32(), r.i32()
        self.fname(r)  # struct name
        r.raw(16)  # StructGuid
        if r.raw(1)[0]:
            r.raw(16)
        if idx != 0 or size <= 0 or r.p + size > end:
            raise ParseError("struct array tag: index %d, size %d" % (idx, size))
        return r.p + size

    def export_data(self, e):
        off, size = e["off"], e["size"]
        if off + size > len(self.stream):
            raise ParseError("export outside package")
        self.spans.clear()
        r = Reader(self.stream, off)
        props = self.props(r, off + size, tolerant=True)
        # The default object of a Blueprint class stores two lists: its own, which holds only the
        # UberGraphFrame marker (a tag without a value), and then the properties of its native parent
        if props and props[0][0] == "UberGraphFrame" and props[-1][0] == "<trailing bytes>":
            props = self.props(r, off + size, tolerant=True)
        # UDataTable: after its own property list and its 4-byte flag come int32 NumRows, then per
        # row an FName and a tagged property list; the next row name follows its None directly
        if self.class_of(e) == "DataTable" and props and props[-1][0] == "<trailing bytes>" \
                and not any(r.d[r.p:r.p + 4]):
            try:
                r.raw(4)
                self._path.append("Row")
                rows = []
                for _ in range(r.i32()):
                    row = "Row[%s]" % self.fname(r)
                    self._path[-1] = row
                    rows.append((row, "Row", [self.props(r, off + size, tail=False)]))
                if off + size - r.p not in (0, 4):
                    raise ParseError("%d bytes after the last row" % (off + size - r.p))
            except (ParseError, struct.error, IndexError):
                rows = None
            finally:
                self._path.pop()
            if rows:
                props = props[:-1] + rows
        return props

    def main_props(self, data=False):
        """(class name, properties) of the asset's main export — or of the export that holds its
        values, with `data`; never raises on odd layouts."""
        e = self.data_export() if data else self.main_export()
        if e is None:
            return None, []
        try:
            return self.class_of(e), self.export_data(e)
        except (ParseError, struct.error, IndexError) as ex:
            return self.class_of(e), [("<unparsed>", "error", str(ex)[:80])]


def fmt(v):
    s = str(v)
    return s if len(s) <= 160 else s[:157] + "..."


def show(props, ind):
    pad = "   " + "  " * (ind - 1)
    for name, typ, val in props:
        if isinstance(val, list) and val and isinstance(val[0], list):
            print("%s%s (%s): list of %d structs" % (pad, name, typ, len(val)))
            for v in val[:6]:
                show(v, ind + 1)
            if len(val) > 6:
                print("%s  ... +%d more" % (pad, len(val) - 6))
        else:
            print("%s%s (%s) = %s" % (pad, name, typ, fmt(val)))


def cmd_dump(a):
    pkg = Package(a.path)
    print("package   :", pkg.package_name)
    for i, e in enumerate(pkg.exports):
        if not a.all and not e["is_asset"]:
            continue
        print("\n[export %d] %s  class=%s  size=%d  asset=%s" % (
            i, pkg.names[e["name"]], pkg.class_of(e), e["size"], e["is_asset"]))
        try:
            show(pkg.export_data(e), 1)
        except ParseError as ex:
            print("   (not tagged property data: %s)" % ex)
    return 0


def cmd_names(a):
    pkg = Package(a.path)
    for i, n in enumerate(pkg.names):
        print(i, n)
    return 0


def iter_assets(root, pattern):
    out = []
    for d, _, fs in os.walk(root):
        out += [os.path.join(d, f) for f in fs if f.endswith(".uasset") and pattern in os.path.join(d, f)]
    return sorted(out)


def load(path):
    try:
        return Package(path)
    except (ParseError, struct.error, IndexError, OSError):
        return None


def cmd_batch(a):
    by_class = collections.OrderedDict()
    files = iter_assets(a.path, a.pattern)
    if a.limit:
        files = files[:a.limit]
    failed = 0
    for p in files:
        pkg = load(p)
        cls, props = (None, []) if pkg is None else pkg.main_props()
        if pkg is None or cls is None:
            failed += 1
            continue
        rel = os.path.relpath(p, a.path).replace("\\", "/")[:-7]
        ent = by_class.setdefault(cls, {"n": 0, "names": collections.Counter(), "samples": []})
        ent["n"] += 1
        for n, _, _ in props:
            ent["names"][n] += 1
        if len(ent["samples"]) < 4:
            ent["samples"].append(rel)
    print("files: %d   classes: %d   unparsed: %d" % (len(files), len(by_class), failed))
    for cls, ent in sorted(by_class.items(), key=lambda kv: -kv[1]["n"]):
        print("\n== %s  (%d assets)" % (cls, ent["n"]))
        print("   properties:", ", ".join(n for n, _ in ent["names"].most_common(a.top)))
        print("   samples   :", " | ".join(ent["samples"]))
    return 0


def cmd_table(a):
    wanted = [w for w in a.props.split(",") if w]
    rows = []
    for p in iter_assets(a.path, a.pattern):
        pkg = load(p)
        if pkg is None:
            continue
        cls, props = pkg.main_props()
        vals = {n: v for n, _, v in props}
        label = vals.get("Name")
        if not isinstance(label, str) or not label or label.startswith("<"):
            label = os.path.basename(p)[:-7]
        rows.append([label, cls] + [vals.get(w, "-") for w in wanted])
    print(" | ".join(["name", "class"] + wanted))
    for row in rows:
        print(" | ".join(fmt(v) for v in row))
    return 0


def encode(span, text, pkg):
    """Bytes for a replacement value; the caller checks the length against the original."""
    t, text = span["type"], text.strip()
    if t == "BoolProperty":
        if text.lower() in ("1", "true", "yes"):
            return b"\x01"
        if text.lower() in ("0", "false", "no"):
            return b"\x00"
        raise ValueError("expected true or false, got %r" % text)
    if t in INT_TYPES:
        try:
            return struct.pack(INT_TYPES[t], int(text, 0))
        except (struct.error, ValueError):
            raise ValueError("%r is not a whole number a %s can hold" % (text, t))
    if t in ("FloatProperty", "DoubleProperty"):
        try:
            return struct.pack("<f" if t == "FloatProperty" else "<d", float(text))
        except ValueError:
            raise ValueError("%r is not a number" % text)
    if t in ("EnumProperty", "NameProperty") or (t == "ByteProperty" and span.get("enum")):
        if text not in pkg.names:
            raise ValueError("%r is not in this asset's name table; adding names is not supported" % text)
        return struct.pack("<ii", pkg.names.index(text), 0)
    raise ValueError("values of type %s cannot be set" % t)


def decode(span, data, names):
    """The value stored at `span` inside byte string `data`, for printing old -> new."""
    t, raw = span["type"], bytes(data[span["start"]:span["start"] + span["size"]])
    if t == "BoolProperty":
        return bool(raw[0])
    if t == "ByteProperty" and not span.get("enum"):
        return raw[0]
    if t in INT_TYPES:
        return struct.unpack(INT_TYPES[t], raw)[0]
    if t == "FloatProperty":
        return r6(struct.unpack("<f", raw)[0])
    if t == "DoubleProperty":
        return r6(struct.unpack("<d", raw)[0])
    if t in ("EnumProperty", "NameProperty", "ByteProperty"):
        i = struct.unpack("<i", raw[:4])[0]
        return names[i] if 0 <= i < len(names) else "<bad %d>" % i
    return raw.hex()


def patch_file(src, edits, out_dir):
    """Overwrite `edits` ({path: value}) in a copy of the asset and write it to `out_dir`.

    Returns (class name, changes). Each change keeps the old and new bytes, so a caller can
    later confirm that a packed container differs from vanilla exactly there and nowhere else.
    Raises ValueError on anything suspicious; nothing is written in that case.
    """
    src = os.path.abspath(src)
    pkg = Package(src)
    cls, before = pkg.main_props(data=True)
    if cls is None or any(t == "error" for _, t, _ in before):
        raise ValueError("%s: cannot be parsed reliably, refusing to patch" % os.path.basename(src))
    stream = bytearray(pkg.stream)
    changes = []
    for path, text in edits.items():
        hits = [s for s in pkg.spans if s["path"] == path]
        if len(hits) != 1:
            raise ValueError("%s: %d editable values named %r (need exactly one)" % (
                os.path.basename(src), len(hits), path))
        s = hits[0]
        new = encode(s, str(text), pkg)
        if len(new) != s["size"]:
            raise ValueError("%s: stored as %d bytes, replacement is %d" % (path, s["size"], len(new)))
        old = bytes(stream[s["start"]:s["start"] + s["size"]])
        stream[s["start"]:s["start"] + s["size"]] = new
        changes.append({"path": path, "type": s["type"], "span": s, "old": old, "new": new,
                        "old_value": decode(s, pkg.stream, pkg.names)})
    out_dir = os.path.abspath(out_dir)
    dst = os.path.join(out_dir, os.path.basename(src))
    if os.path.normcase(out_dir) == os.path.normcase(os.path.dirname(src)):
        raise ValueError("refusing to write into the input's own directory; use a staging directory")
    os.makedirs(out_dir, exist_ok=True)
    body = len(pkg.stream) - pkg.total_header
    with open(dst, "wb") as f:
        f.write(stream[:pkg.total_header])
    with open(dst[:-7] + ".uexp", "wb") as f:
        f.write(stream[pkg.total_header:] + pkg.uexp[body:])
    check = Package(dst)  # the copy must reload and differ only where intended
    cls2, after = check.main_props(data=True)
    moved = [i for i, (b, c) in enumerate(zip(before, after)) if b != c]

    def under(name, path):  # is `path` inside the top-level property `name`?
        return path == name or path.startswith(name + ".") or path.startswith(name + "[")

    wanted = {b[0] for b in before for c in changes if under(b[0], c["path"])}
    if len(before) != len(after) or {before[i][0] for i in moved} - wanted:
        raise ValueError("verification failed: the copy changed in unexpected places")
    for c in changes:
        c["new_value"] = decode(c["span"], check.stream, pkg.names)
        c["bytes_changed"] = sum(1 for x, y in zip(c["old"], c["new"]) if x != y)
    return cls, changes


def cmd_set(a):
    if not a.set:
        raise SystemExit("nothing to do: give at least one --set Path=Value")
    if not a.out_dir:
        raise SystemExit("--out-dir is required")
    edits = {}
    for spec in a.set:
        path, sep, text = spec.partition("=")
        if not sep:
            raise SystemExit("%r is not PATH=VALUE" % spec)
        edits[path] = text
    try:
        cls, changes = patch_file(a.path, edits, a.out_dir)
    except ValueError as ex:
        raise SystemExit(ex)
    print("%s [%s] -> %s" % (os.path.basename(a.path), cls, os.path.join(os.path.abspath(a.out_dir), os.path.basename(a.path))))
    for c in changes:
        print("   %-46s %s -> %s   (%s, %d bytes)" % (
            c["path"], fmt(c["old_value"]), fmt(c["new_value"]), c["type"], len(c["new"])))
    total = sum(c["bytes_changed"] for c in changes)
    print("   %d bytes differ from the original; the copy reloads and parses" % total)
    return 0


EDITABLE = ("BoolProperty", "FloatProperty", "DoubleProperty", "EnumProperty") + tuple(INT_TYPES)


def cmd_values(a):
    """Tab-separated list of every value `set` can change: asset, path, type, current value."""
    n = 0
    for p in iter_assets(a.path, a.pattern):
        pkg = load(p)
        if pkg is None:
            continue
        rel = os.path.relpath(p, a.path).replace("\\", "/")[:-7]
        pkg.main_props(data=True)
        for s in pkg.spans:
            if s["type"] in EDITABLE or (s["type"] == "ByteProperty" and s.get("enum")):
                print("\t".join([rel, s["path"], s["type"], str(decode(s, pkg.stream, pkg.names))]))
                n += 1
    print("# %d editable values" % n, file=sys.stderr)
    return 0 if n else 1


def main():
    sys.stdout.reconfigure(encoding="gbk", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["dump", "names", "batch", "table", "values", "set"])
    ap.add_argument("path")
    ap.add_argument("--all", action="store_true", help="dump: show every export, not just the asset")
    ap.add_argument("--pattern", default=".uasset")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--top", type=int, default=40, help="batch: property names to show per class")
    ap.add_argument("--props", default="", help="table: comma-separated property names")
    ap.add_argument("--set", action="append", default=[], metavar="PATH=VALUE",
                    help="set: one replacement value; repeat for each value")
    ap.add_argument("--out-dir", help="set: staging directory for the patched .uasset/.uexp")
    a = ap.parse_args()
    return {"dump": cmd_dump, "names": cmd_names, "batch": cmd_batch, "table": cmd_table,
            "values": cmd_values, "set": cmd_set}[a.mode](a)


if __name__ == "__main__":
    sys.exit(main())
