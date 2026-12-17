"""Copy the files that may be published into release\\src\\ and check them before they leave this machine.

What goes out: specs, the two package readmes in installer\\, release.json, the build tools and the
public README / .gitignore / LICENSE from github\\. What stays: PROJECT.md, AGENTS.md, docs\\, evidence\\,
runtime\\, dist\\, release\\ itself, the local install script in installer\\ and tools\\local.* (this
machine's paths). Every text file in the copy is scanned for local paths and account names; the
script stops on the first hit.

Usage:  python tools\\export_source.py          (then look at release\\src before creating a repository from it)
"""
import io
import os
import shutil
import stat
import sys

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(PROJ, "release", "src")
TOOLS = ("build_mod.py", "native_store.py", "native_store_selftest.py", "verify_mod.py", "uasset_probe.py",
         "regress.py", "install_mod.py", "install_mod_selftest.py", "paths.py", "build_release.py",
         "export_source.py")


def _leaks():
    # Spelled in pieces, so that this file does not itself contain the strings it looks for.
    return ("deepseek" + "-workspace", "Steam" + "Library", "D:" + "\\", "D:" + "/", "E:" + "\\", "E:" + "/",
            "145" + "34", "yun" + "@local", "_" + "\u667a\u80fd\u4f53")


LEAKS = _leaks()
TEXT = (".py", ".ps1", ".bat", ".md", ".json", ".gitignore")


def copy(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(src, dst)


def tree(src, dst):
    for dp, dn, fn in os.walk(src):
        dn[:] = [d for d in dn if d != "__pycache__"]
        for f in fn:
            copy(os.path.join(dp, f), os.path.join(dst, os.path.relpath(os.path.join(dp, f), src)))


def _writable_retry(func, path, _exc):
    """Let rmtree remove read-only files (git object files carry that attribute)."""
    os.chmod(path, stat.S_IWRITE)
    func(path)


if os.path.isdir(OUT):
    shutil.rmtree(OUT, onerror=_writable_retry)  # our own previous export inside release\\
tree(os.path.join(PROJ, "specs"), os.path.join(OUT, "specs"))
for readme in ("README.md", "README_zh-CN.md"):  # the script installer in installer\ is for this machine only
    copy(os.path.join(PROJ, "installer", readme), os.path.join(OUT, "installer", readme))
for t in TOOLS:
    copy(os.path.join(PROJ, "tools", t), os.path.join(OUT, "tools", t))
copy(os.path.join(PROJ, "release.json"), os.path.join(OUT, "release.json"))
for name in ("README.md", ".gitignore", "LICENSE"):
    if os.path.isfile(os.path.join(PROJ, "github", name)):
        copy(os.path.join(PROJ, "github", name), os.path.join(OUT, name))
    elif name != "LICENSE":
        raise SystemExit("github\\%s is missing" % name)

files = 0
total = 0
for dp, dn, fn in os.walk(OUT):
    for f in fn:
        full = os.path.join(dp, f)
        if f.startswith("local."):
            raise SystemExit("local path file would be published: %s" % full)
        if f.lower().endswith(TEXT) or f in (".gitignore",):
            text = io.open(full, encoding="utf-8-sig", errors="replace").read()
            hits = sorted(set(leak for leak in LEAKS if leak in text))
            if hits:
                raise SystemExit("%s contains %s" % (os.path.relpath(full, OUT), ", ".join(hits)))
        files += 1
        total += os.path.getsize(full)
print("exported %d files, %d bytes to %s" % (files, total, OUT))
print("no local paths or account names found in text files")
