"""Where the tools find things on this machine. No path is hard-coded anywhere in this folder.

Game folder (the one that holds ASF), first one that is set wins:
  ADD_GAME_DIR   environment variable
  local.gamepath a one-line text file next to this script (write it yourself, git ignores it)
retoc (the packer, https://github.com/trumank/retoc/releases), first one that is set wins:
  RETOC          environment variable with the full path of retoc.exe
  retoc / retoc.exe on PATH
  local.retoc    a one-line text file next to this script
"""
import os
import shutil
import sys

TOOLS = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(TOOLS)
PAKS_SUFFIX = os.path.join("ASF", "Content", "Paks")


def _local(name):
    try:
        with open(os.path.join(TOOLS, name), encoding="utf-8-sig") as h:
            return h.readline().strip()
    except OSError:
        return ""


def game_dir():
    given = os.environ.get("ADD_GAME_DIR", "").strip() or _local("local.gamepath")
    if not given:
        sys.exit("Game folder not set. Set ADD_GAME_DIR to the Aliens: Dark Descent folder (the one that holds ASF),"
                 " or write that folder into tools\\local.gamepath.")
    given = os.path.expandvars(given.strip().strip('"'))
    if not os.path.isdir(os.path.join(given, PAKS_SUFFIX)):
        sys.exit("Not a game folder, ASF\\Content\\Paks is missing: %s" % given)
    return given


GAME_PAKS = os.path.join(game_dir(), PAKS_SUFFIX)

RETOC = (os.environ.get("RETOC", "").strip()
         or shutil.which("retoc") or shutil.which("retoc.exe")
         or _local("local.retoc"))
if not RETOC or not os.path.isfile(RETOC):
    sys.exit("retoc.exe not found. Set RETOC to its full path, put it on PATH, or write the path into tools\\local.retoc.")
