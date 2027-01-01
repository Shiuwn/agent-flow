#!/bin/sh
set -eu
umask 077
cd "$(dirname "$0")"
python="${PYTHON:-python3}"
"$python" - <<'PY'
import os,shlex,sys,tempfile
from pathlib import Path
if sys.version_info<(3,11):raise SystemExit("Python 3.11+ required")
import yaml
target=Path.home()/".local/bin/agent-flow"
target.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
marker="# Agent Flow local launcher v1"
if target.is_symlink() or target.exists() and marker not in target.read_text().splitlines()[:2]:
    raise SystemExit("Existing agent-flow command was preserved")
with tempfile.NamedTemporaryFile(mode="w",dir=target.parent,delete=False) as f:
    f.write("#!/bin/sh\n"+marker+"\nexec "+shlex.join([sys.executable,"-E","-s",str(Path.cwd()/"agent-flow")])+' "$@"\n')
os.chmod(f.name,0o700)
os.replace(f.name,target)
print(target)
PY
