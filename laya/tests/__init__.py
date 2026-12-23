import atexit
import os
from pathlib import Path
import shutil
import tempfile

# Developer shells export VISTACK_LAYA_JEV=1, a TypeSafe key, and Cloudflare credentials, which
# send opted-in engines to live hosted tiers.
for _name in [name for name in os.environ if name.startswith(("VISTACK_LAYA_", "TYPESAFE_", "CLOUDFLARE_")) or name == "OLLAMA_HOST"]:
    del os.environ[_name]
# The machine cache holds the Jev refusal file, tier outages, and project approvals, and the home
# directory is its default parent; no test may read or write either.
_sandbox = Path(tempfile.mkdtemp(prefix="laya-tests-"))
atexit.register(shutil.rmtree, _sandbox, ignore_errors=True)
os.environ["HOME"] = str(_sandbox / "home")
os.environ["VISTACK_LAYA_CACHE_DIR"] = str(_sandbox / "cache")
