#!/usr/bin/env bash
# Builds the single-file executable dist/comp5700 with PyInstaller.
set -euo pipefail
cd "$(dirname "$0")"
pyinstaller --noconfirm --onefile --name comp5700 \
  --collect-data transformers --collect-data kernels --copy-metadata transformers --copy-metadata tokenizers \
  --copy-metadata huggingface_hub --copy-metadata safetensors --copy-metadata accelerate \
  --copy-metadata torch --copy-metadata tqdm --copy-metadata regex \
  --copy-metadata packaging --copy-metadata filelock --copy-metadata numpy --copy-metadata pyyaml \
  main.py
echo "Built dist/comp5700"
