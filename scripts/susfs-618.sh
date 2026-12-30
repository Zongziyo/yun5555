#!/usr/bin/env bash
# Apply the SUSFS kernel-side patch (6.18) and flip BakaSU's hook choice to SUSFS.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC="${SRC:?SRC must point to the ACK 6.18 kernel tree}"

SUSFS_URL="https://raw.githubusercontent.com/StrayLoaf/StrayLoaf/main/recipe/dby-w09/ACK-6.18-Loaf/patches/50_add_susfs_in_kernel-6.18.patch"
PATCH_DIR="$REPO_ROOT/susfs"
PATCH_FILE="$PATCH_DIR/50_add_susfs_in_kernel-6.18.patch"

mkdir -p "$PATCH_DIR"
echo "=== Fetching SUSFS 6.18 kernel patch ==="
curl -LSsf --retry 8 --retry-delay 5 --retry-all-errors --connect-timeout 20 "$SUSFS_URL" -o "$PATCH_FILE"
[ -s "$PATCH_FILE" ] || { echo "ERROR: SUSFS patch download failed" >&2; exit 1; }
echo "SUSFS patch size: $(stat -c %s "$PATCH_FILE") bytes"

if grep -q "susfs_show_version\|susfs_init" "$SRC/fs/susfs.c" 2>/dev/null; then
  echo "NOTE: SUSFS already present in tree, skipping apply"
else
  echo "=== Applying SUSFS kernel patch ==="
  if git -C "$SRC" apply --check -p1 "$PATCH_FILE" 2>/dev/null; then
    git -C "$SRC" apply -p1 "$PATCH_FILE"
    echo "Applied with git apply"
  else
    echo "git apply --check failed, falling back to patch(1)"
    patch -p1 -d "$SRC" --forward --batch < "$PATCH_FILE" || {
      echo "ERROR: SUSFS patch does not apply cleanly to this tree" >&2
      exit 1
    }
  fi
fi

[ -f "$SRC/fs/susfs.c" ] || { echo "ERROR: fs/susfs.c missing after patch" >&2; exit 1; }

FRAG="$REPO_ROOT/alioth-ack618.fragment"
python3 - "$FRAG" <<'PY'
import sys
from pathlib import Path

path = Path(sys.argv[1])
text = path.read_text(encoding="utf-8")

block = """# --- SUSFS (BakaSU inline hook) ---
CONFIG_KSU_SUSFS=y
CONFIG_KSU_SUSFS_SUS_PATH=y
CONFIG_KSU_SUSFS_SUS_MOUNT=y
CONFIG_KSU_SUSFS_SUS_KSTAT=y
CONFIG_KSU_SUSFS_SPOOF_UNAME=y
CONFIG_KSU_SUSFS_SPOOF_CMDLINE_OR_BOOTCONFIG=y
CONFIG_KSU_SUSFS_OPEN_REDIRECT=y
CONFIG_KSU_SUSFS_SUS_MAP=y
CONFIG_KSU_SUSFS_HIDE_KSU_SUSFS_SYMBOLS=y
CONFIG_KSU_SUSFS_PRIORITY_UID_FILTER=y
CONFIG_KSU_SUSFS_ENABLE_LOG=y
"""

if "CONFIG_KSU_SUSFS=y" not in text:
    text = text.replace("CONFIG_KSU_TRACEPOINT_HOOK=y",
                        "# CONFIG_KSU_TRACEPOINT_HOOK is not set\n" + block.rstrip("\n"),
                        1)
    path.write_text(text, encoding="utf-8")
    print("fragment: switched hook choice to SUSFS and added sub-options")
else:
    print("fragment: SUSFS already configured")
PY

if grep -q "CONFIG_KSU_TRACEPOINT_HOOK" "$REPO_ROOT/scripts/build-ci.sh"; then
  sed -i 's/ CONFIG_KSU_TRACEPOINT_HOOK/ CONFIG_KSU_SUSFS/' "$REPO_ROOT/scripts/build-ci.sh"
  echo "build-ci.sh: whitelist now asserts CONFIG_KSU_SUSFS=y"
fi

echo "=== SUSFS 6.18 patched into $SRC ==="
grep -c "CONFIG_KSU_SUSFS" "$FRAG" || true
