#!/usr/bin/env python3
"""Resolve the hunks of 50_add_susfs_in_kernel-6.18.patch that do not apply to
freshly to the alioth ACK 6.18 (psyche) tree.

Upstream patch is pinned in scripts/susfs-618.sh; four files differ from the
StrayLoaf tree this patch was cut against:
  fs/namespace.c (clone_mnt)  fs/stat.c (vfs_getattr_nosec)
  fs/proc/task_mmu.c (include + show_smaps_rollup)
The hunks are reproduced here by hand with anchors that exist in the psyche
tree. Idempotent: an already-inserted block is detected by normalized content.
"""
import re
import sys
from pathlib import Path

root = Path(sys.argv[1] if len(sys.argv) > 1 else ".")


def norm(s):
    return re.sub(r"\s+", " ", s).strip()


def patch_file(rel, old, new):
    p = root / rel
    text = p.read_text(encoding="utf-8")
    if norm(new) in norm(text):
        print(f"[skip] {rel}: already patched")
        return
    if text.count(old) != 1:
        print(f"[FAIL] {rel}: anchor found {text.count(old)} times")
        sys.exit(2)
    p.write_text(text.replace(old, new, 1), encoding="utf-8")
    print(f"[ok] {rel}")


# ---------------------------------------------------------------- namespace.c
patch_file(
    "fs/namespace.c",
    """\tstruct mount *mnt;
\tint err;

\tmnt = alloc_vfsmnt(old->mnt_devname);
""",
    """\tstruct mount *mnt;
\tint err;
#ifdef CONFIG_KSU_SUSFS_SUS_MOUNT
\tbool is_mnt_ksu_unshared = false;
#endif

#ifdef CONFIG_KSU_SUSFS_SUS_MOUNT
\t/* If /sdcard/Android is not decrypted yet, keep checking ksu mounts. */
\tif (static_branch_unlikely(&susfs_is_sdcard_android_data_not_decrypted)) {
\t\tif (susfs_is_current_ksu_domain()) {
\t\t\tif (flag & CL_COPY_MNT_NS) {
\t\t\t\tmnt = susfs_alloc_unshare_ksu_vfsmnt(old->mnt_devname,
\t\t\t\t\t\t\t\t     old->mnt_id);
\t\t\t\tis_mnt_ksu_unshared = true;
\t\t\t\tgoto bypass_orig_flow;
\t\t\t}
\t\t\tmnt = susfs_alloc_non_unshare_ksu_vfsmnt(old->mnt_devname);
\t\t\tgoto bypass_orig_flow;
\t\t}
\t}

\t/* Fake mnt_id for anything carrying a ksu-assigned id already. */
\tif (old->mnt_id >= DEFAULT_KSU_MNT_ID) {
\t\tmnt = susfs_alloc_non_unshare_ksu_vfsmnt(old->mnt_devname);
\t\tgoto bypass_orig_flow;
\t}
#endif /* CONFIG_KSU_SUSFS_SUS_MOUNT */

\tmnt = alloc_vfsmnt(old->mnt_devname);
#ifdef CONFIG_KSU_SUSFS_SUS_MOUNT
bypass_orig_flow:
#endif /* CONFIG_KSU_SUSFS_SUS_MOUNT */
""",
)

patch_file(
    "fs/namespace.c",
    """\tmnt->mnt.mnt_flags = READ_ONCE(old->mnt.mnt_flags) &
\t\t\t     ~MNT_INTERNAL_FLAGS;
""",
    """\tmnt->mnt.mnt_flags = READ_ONCE(old->mnt.mnt_flags) &
\t\t\t     ~MNT_INTERNAL_FLAGS;
#ifdef CONFIG_KSU_SUSFS_SUS_MOUNT
\tif (unlikely(is_mnt_ksu_unshared))
\t\tmnt->mnt.mnt_flags |= VFSMOUNT_MNT_FLAGS_KSU_UNSHARED_MNT;
#endif /* CONFIG_KSU_SUSFS_SUS_MOUNT */
""",
)

# --------------------------------------------------------------------- stat.c
patch_file(
    "fs/stat.c",
    """\tidmap = mnt_idmap(path->mnt);
\tif (inode->i_op->getattr) {
""",
    """\tidmap = mnt_idmap(path->mnt);
#ifdef CONFIG_KSU_SUSFS_SUS_KSTAT
\tif (susfs_is_current_app_uid()) {
\t\tbool is_fuse = false;

\t\tif (susfs_is_inode_sus_kstat(d_backing_inode(path->dentry), &is_fuse)) {
\t\t\tif (!is_fuse) {
\t\t\t\tstat->mnt_id = real_mount(path->mnt)->mnt_id;
\t\t\t\tstat->result_mask |= STATX_SUS_KSTAT;
\t\t\t}
\t\t\tstat->mnt_id = real_mount(path->mnt)->mnt_id;
\t\t\tstat->result_mask |= STATX_SUS_KSTAT_FUSE;
\t\t}
\t}
#endif /* CONFIG_KSU_SUSFS_SUS_KSTAT */
\tif (inode->i_op->getattr) {
""",
)

patch_file(
    "fs/stat.c",
    """\t} else {
\t\tgeneric_fillattr(idmap, request_mask, inode, stat);
\t}

\t/*
\t * If this is a block device inode, override the filesystem attributes
""",
    """\t} else {
\t\tgeneric_fillattr(idmap, request_mask, inode, stat);
\t}
#ifdef CONFIG_KSU_SUSFS_SUS_KSTAT
\tif (stat->result_mask & STATX_SUS_KSTAT) {
\t\tsusfs_sus_kstat_spoof_generic_fillattr(inode, stat, STATX_SUS_KSTAT);
\t\treturn 0;
\t}
\tif (stat->result_mask & STATX_SUS_KSTAT_FUSE) {
\t\tsusfs_sus_kstat_spoof_generic_fillattr(inode, stat,
\t\t\t\t\t\t      STATX_SUS_KSTAT_FUSE);
\t\treturn 0;
\t}
#endif /* CONFIG_KSU_SUSFS_SUS_KSTAT */

\t/*
\t * If this is a block device inode, override the filesystem attributes
""",
)

# ------------------------------------------------------------ proc/task_mmu.c
patch_file(
    "fs/proc/task_mmu.c",
    """#include <trace/hooks/mm.h>

#include <asm/elf.h>
""",
    """#include <trace/hooks/mm.h>
#if defined(CONFIG_KSU_SUSFS_SUS_KSTAT) || defined(CONFIG_KSU_SUSFS_SUS_MAP) || defined(CONFIG_KSU_SUSFS_OPEN_REDIRECT)
#include <linux/susfs_def.h>
#endif

#include <asm/elf.h>
""",
)

patch_file(
    "fs/proc/task_mmu.c",
    """\tdo {
\t\tsmap_gather_stats(priv, vma, &mss, 0);
\t\tlast_vma_end = vma->vm_end;
""",
    """\tdo {
#ifdef CONFIG_KSU_SUSFS_SUS_MAP
\t\t/* Hidden-by-susfs mappings are not accounted in the rollup. */
\t\tif (!(vma->vm_file && SUSFS_IS_INODE_SUS_MAP(file_inode(vma->vm_file))))
#endif
\t\t\tsmap_gather_stats(priv, vma, &mss, 0);
\t\tlast_vma_end = vma->vm_end;
""",
)

print("susfs fixups done")
