#!/usr/bin/env python3
"""Make inline-encryption key eviction safe when the fallback was never set up.

Seen on alioth (Redmi K40, ACK 6.18.68-Ikun-KirinNova) as a hard panic that
kicks the phone back to the bootloader:

    Unable to handle kernel NULL pointer dereference
    ESR = 0x96000005  (level 1 translation fault, read)
    pc : _blk_crypto_evict_key+0x14/0x1b0
    Call trace:
      _blk_crypto_evict_key+0x14
      blk_crypto_fallback_evict_key+0x20/0x30
      dm_table_add_target+0x18c/0x3a0
      table_load+0x110/0x3ac
      dm_ctl_ioctl+0x424/0x5f4

Why it happens:

  * blk_crypto_fallback_profile is a global pointer allocated lazily by
    blk_crypto_fallback_start_using_mode(), i.e. only when some I/O actually
    falls back to the crypto API instead of using inline crypto hardware.
  * blk_crypto_fallback_evict_key() dereferences it unconditionally.  When a
    dm table is loaded and an inline-encryption key is evicted
    (dm_keyslot_evict -> blk_crypto_evict_key -> fallback path, because the
    underlying bdev has no native crypto profile), the global is still NULL and
    __blk_crypto_evict_key(NULL, key) faults on profile->num_slots.

Fix: nothing to evict when the fallback profile was never allocated, so return
0 (same as __blk_crypto_evict_key() does for keys that are not in a keyslot).
Also make __blk_crypto_evict_key() itself tolerate a NULL profile so no other
caller can reproduce the crash.
"""
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-blk-crypto-evict-null.py <kernel-tree>")

SRC = Path(sys.argv[1])

FALLBACK_OLD = """int blk_crypto_fallback_evict_key(const struct blk_crypto_key *key)
{
	return __blk_crypto_evict_key(blk_crypto_fallback_profile, key);
}"""

FALLBACK_NEW = """int blk_crypto_fallback_evict_key(const struct blk_crypto_key *key)
{
	/*
	 * alioth: blk_crypto_fallback_profile is allocated lazily by
	 * blk_crypto_fallback_start_using_mode().  If the crypto API fallback
	 * was never initialised there are no keyslots to evict, and handing the
	 * NULL profile to __blk_crypto_evict_key() panics (level 1 translation
	 * fault) while a dm table is being loaded.
	 */
	if (!blk_crypto_fallback_profile)
		return 0;
	return __blk_crypto_evict_key(blk_crypto_fallback_profile, key);
}"""

PROFILE_MARKER = "/* alioth: tolerate a NULL profile"

PROFILE_OLD = """int __blk_crypto_evict_key(struct blk_crypto_profile *profile,
			   const struct blk_crypto_key *key)
{
	struct blk_crypto_keyslot *slot;
	int err;

	if (profile->num_slots == 0) {"""

PROFILE_NEW = """int __blk_crypto_evict_key(struct blk_crypto_profile *profile,
			   const struct blk_crypto_key *key)
{
	struct blk_crypto_keyslot *slot;
	int err;

	/* alioth: tolerate a NULL profile (fallback never initialised) */
	if (!profile)
		return 0;

	if (profile->num_slots == 0) {"""


def patch(relpath, old, new, marker):
    p = SRC / relpath
    if not p.is_file():
        raise SystemExit(f"ERROR: missing file {p}")
    s = p.read_text()
    if marker in s:
        print(f"already patched: {relpath}")
        return
    if old not in s:
        raise SystemExit(f"ERROR: anchor not found in {relpath}")
    p.write_text(s.replace(old, new, 1))
    print(f"patched: {relpath}")


patch("block/blk-crypto-fallback.c", FALLBACK_OLD, FALLBACK_NEW,
      "if (!blk_crypto_fallback_profile)")
patch("block/blk-crypto-profile.c", PROFILE_OLD, PROFILE_NEW, PROFILE_MARKER)

print("blk-crypto evict NULL-deref fix applied")
