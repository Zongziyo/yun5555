#!/usr/bin/env bash
# Apply the SUSFS 6.18 kernel-side patch to the alioth ACK 6.18 (psyche) tree
# and flip BakaSU's hook choice to SUSFS.
#
# Upstream: StrayLoaf/StrayLoaf recipe/dby-w09/ACK-6.18-Loaf (pinned).
# Four files differ from the tree that patch was cut against; the rejected
# hunks are re-applied by scripts/susfs-fixups.py.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC="${SRC:?SRC must point to the ACK 6.18 kernel tree}"

SUSFS_PIN="0814acb666b1503a31044bece2bbf98b87e9320d"
SUSFS_URL="https://raw.githubusercontent.com/StrayLoaf/StrayLoaf/${SUSFS_PIN}/recipe/dby-w09/ACK-6.18-Loaf/patches/50_add_susfs_in_kernel-6.18.patch"
PATCH_DIR="$REPO_ROOT/susfs"
PATCH_FILE="$PATCH_DIR/50_add_susfs_in_kernel-6.18.patch"

mkdir -p "$PATCH_DIR"
echo "=== Fetching SUSFS 6.18 kernel patch (pinned) ==="
curl -LSsf --retry 8 --retry-delay 5 --retry-all-errors --connect-timeout 20 \
  "$SUSFS_URL" -o "$PATCH_FILE"
SIZE=$(stat -c %s "$PATCH_FILE")
echo "SUSFS patch size: $SIZE bytes"
[ "$SIZE" -gt 100000 ] || { echo "ERROR: SUSFS patch looks truncated/invalid" >&2; exit 1; }

if [ -f "$SRC/fs/susfs.c" ]; then
  echo "NOTE: fs/susfs.c already present, assuming SUSFS applied"
else
  echo "=== Applying SUSFS kernel patch (partial apply expected) ==="
  set +e
  patch -p1 -d "$SRC" --forward --batch --no-backup-if-mismatch < "$PATCH_FILE" \
    > "$PATCH_DIR/apply.log" 2>&1
  APPLY_RC=$?
  set -e
  echo "patch rc=$APPLY_RC (1 = some hunks rejected, expected)"
  grep 'FAILED' "$PATCH_DIR/apply.log" || true
fi

echo "=== Re-applying the rejected hunks by hand ==="
python3 "$REPO_ROOT/scripts/susfs-fixups.py" "$SRC"

UNKNOWN=$(find "$SRC" -name '*.rej' ! -path '*/fs/namespace.c.rej' \
  ! -path '*/fs/stat.c.rej' ! -path '*/fs/proc/task_mmu.c.rej' | head -5)
if [ -n "$UNKNOWN" ]; then
  echo "ERROR: unexpected rejected hunks:" >&2
  echo "$UNKNOWN" >&2
  exit 1
fi
find "$SRC" -name '*.rej' -delete

for sym in susfs_version susfs_is_current_ksu_domain susfs_is_inode_sus_kstat; do
  grep -q "$sym" "$SRC/fs/susfs.c" || { echo "ERROR: $sym missing from fs/susfs.c" >&2; exit 1; }
done
grep -q "CONFIG_KSU_SUSFS" "$SRC/fs/Makefile" || { echo "ERROR: fs/Makefile does not build susfs" >&2; exit 1; }
echo "SUSFS kernel side verified in $SRC"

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
    print("fragment: hook choice switched to SUSFS, sub-options added")
else:
    print("fragment: SUSFS already configured")
PY

if grep -q "CONFIG_KSU_TRACEPOINT_HOOK" "$REPO_ROOT/scripts/build-ci.sh"; then
  sed -i 's/ CONFIG_KSU_TRACEPOINT_HOOK/ CONFIG_KSU_SUSFS/' "$REPO_ROOT/scripts/build-ci.sh"
  echo "build-ci.sh: whitelist now asserts CONFIG_KSU_SUSFS=y"
fi

echo "=== SUSFS 6.18 ready ==="
grep -c "CONFIG_KSU_SUSFS" "$FRAG" || true
