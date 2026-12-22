#!/usr/bin/env python3
"""Build an update from this repo.

    python3 release/build.py "What's new, in a sentence"

Reads the number in VERSION, writes dist/woodradio-update-vNN.tar.gz and
updates version.json to match. Then, in this order:

  1. commit and push the code to main (without version.json)
  2. put the tar.gz on the "updates" branch (replacing the old one) and push
  3. commit and push version.json to main

version.json goes last: it's what tells the radio an update exists, so the
file has to be there first.
"""
import hashlib
import json
import os
import subprocess
import sys
import tarfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP = ("release/", ".gitignore", ".gitattributes", "README.md", "version.json")
PRIVATE = ("config.py", "settings/")

if len(sys.argv) != 2:
    sys.exit(__doc__)
version = int(open(os.path.join(ROOT, "VERSION")).read())
files = subprocess.run(["git", "-C", ROOT, "ls-files", "-z"], check=True, capture_output=True,
                       text=True).stdout.split("\0")
files = [f for f in files if f and not f.startswith(SKIP)]
if any(f.startswith(PRIVATE) for f in files):
    sys.exit("config.py or settings/ is in the repo - take it out first.")

for f in files:
    if f.endswith(".py"):
        compile(open(os.path.join(ROOT, f), encoding="utf-8").read(), f, "exec")


def owner(info):
    info.uid = info.gid = 0
    info.uname = info.gname = "root"
    return info


os.makedirs(os.path.join(ROOT, "dist"), exist_ok=True)
name = f"woodradio-update-v{version}.tar.gz"
out = os.path.join(ROOT, "dist", name)
with tarfile.open(out, "w:gz") as tf:
    for f in files:
        tf.add(os.path.join(ROOT, f), "woodradio/" + f, filter=owner)

feed = {"version": version,
        "url": f"https://raw.githubusercontent.com/Juge88/woodradio/updates/{name}",
        "md5": hashlib.md5(open(out, "rb").read()).hexdigest(),
        "size": os.path.getsize(out),
        "notes": sys.argv[1]}
with open(os.path.join(ROOT, "version.json"), "w") as fh:
    json.dump(feed, fh, indent=2)
    fh.write("\n")
print(f"{out}  ({len(files)} files, {feed['size']:,} bytes)")
