#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if ! command -v python3.13 >/dev/null; then
  echo 'Install Python 3.13 from python.org and run this again.'
  exit 1
fi
(cd ../frontend && npm ci && npm run build)
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest discover
.venv/bin/python -m PyInstaller --noconfirm companion.spec
echo "Built $PWD/dist/Token Cat.app"
bash package-mac.sh "$(uname -m)"
open -R "$PWD/dist/token-cat-v0.2.2-macos-$(uname -m).dmg"
