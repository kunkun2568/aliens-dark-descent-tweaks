# Self-test of tools\install_mod.py against a fake game folder (the real game folder is never touched):
# the module is loaded with DIST and PAKS pointed at a scratch directory.
# usage: python -I install_mod_selftest.py     (prints a record for evidence\)
import importlib.util
import os
import shutil
import sys
import tempfile
import time

sys.stdout.reconfigure(encoding="gbk", errors="replace")
PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
T = os.path.join(tempfile.gettempdir(), time.strftime("%Y%m%d") + "-installtest")
dist, paks = os.path.join(T, "dist"), os.path.join(T, "paks")
shutil.rmtree(T, ignore_errors=True)
os.makedirs(os.path.join(dist, "zTest"))
os.makedirs(paks)
for s in (".pak", ".utoc", ".ucas"):
    open(os.path.join(dist, "zTest", "zTest_P" + s), "wb").write(b"built here" + s.encode())

spec = importlib.util.spec_from_file_location("im", os.path.join(PROJ, "tools", "install_mod.py"))
im = importlib.util.module_from_spec(spec)
spec.loader.exec_module(im)
im.DIST, im.PAKS = dist, paks
folder = os.path.join(paks, "zTest")
results = []


def run(label, expect, fn, *a):
    """expect: 'ok' or 'refuse'. A refusal must leave the folder exactly as it was."""
    before = sorted(os.listdir(folder)) if os.path.isdir(folder) else None
    try:
        fn(list(a))
        got = "ok"
    except SystemExit as e:
        got = "refuse"
        note = str(e).strip()
    after = sorted(os.listdir(folder)) if os.path.isdir(folder) else None
    kept = (got == "ok") or (before == after)
    results.append(got == expect and kept)
    print("%s  %-46s expected %s, got %s%s" % ("PASS" if got == expect and kept else "FAIL", label, expect, got,
                                               "" if got == "ok" else "  |  " + note[:70]))


print("install_mod.py self-test  %s   (fake Paks: scratch, real game folder untouched)" % time.strftime("%Y-%m-%d %H:%M"))
run("install into an empty Paks", "ok", im.do_install, "zTest")
print("      state: %s   files: %s" % (im.state("zTest"), ", ".join(sorted(os.listdir(folder)))))
open(os.path.join(folder, "zTest_P.pak"), "wb").write(b"an older build")          # our name, different content
run("install again over our own older file", "ok", im.do_install, "zTest")
print("      state: %s" % im.state("zTest"))
open(os.path.join(folder, "zTest_P.pak"), "ab").write(b" + edited by hand")
run("remove when one of our files was edited", "refuse", im.do_remove, "zTest")
run("install when one of our files was edited", "ok", im.do_install, "zTest")
print("      state: %s" % im.state("zTest"))
open(os.path.join(folder, "someone-elses.mod"), "wb").write(b"not ours")
run("remove when the folder holds a foreign file", "refuse", im.do_remove, "zTest")
run("install when the folder holds a foreign file", "refuse", im.do_install, "zTest")
print("      foreign file still there: %s   state: %s" % (os.path.isfile(os.path.join(folder, "someone-elses.mod")), im.state("zTest")))
os.remove(os.path.join(folder, "someone-elses.mod"))
run("remove a name that was not built here", "refuse", im.do_remove, "zNope")
run("remove a name with a path in it", "refuse", im.do_remove, "..\\..\\x")
run("remove after the foreign file is gone", "ok", im.do_remove, "zTest")
print("      folder gone: %s   remove again: " % (not os.path.exists(folder)), end="")
run("remove what is already absent", "ok", im.do_remove, "zTest")
print("RESULT: %d / %d passed" % (sum(results), len(results)))
shutil.rmtree(T, ignore_errors=True)
print("scratch removed:", not os.path.exists(T))
