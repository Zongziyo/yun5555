#!/usr/bin/env python3
"""alioth SDX55M fixes for the 6.18.68 (run73 baseline) tree.

Every change here is derived from on-device evidence collected on 2026-12-31 /
2027-01-01, not from guesswork:

Fix 1 -- psyche_mhi_fast_suspend default OFF
    Evidence: after service.sh finally ran /vendor/bin/ks, subsys0 reported
    ONLINE and EE went to AMSS, then ~3 minutes later the modem fell back to
    "EE: SECONDARY BOOTLOADER" and subsys0 went OFFLINE with no kernel log at
    all. The 3-minute mark is exactly when the display sleeps and the system
    enters s2idle; psyche's software M3_FAST path is what runs then. Hardware
    M3 (mhi_pm_suspend) is the path Qualcomm's own SDX55M firmware expects, so
    default the fast path off and keep it available as a module parameter.

Fix 2 -- allow MHI power-up while the modem sits in SECONDARY BOOTLOADER
    Evidence: once EE == SBL, mhi_power_up() refuses with
    "SECONDARY BOOTLOADER is not a valid EE for power on" (probe -5), and a
    PCI reset then drives the link into D3cold where it never comes back
    (probe -22). In practice that means one modem hiccup costs a full device
    reboot. SBL is a perfectly valid flashless-boot stage: powering up from it
    makes BHI re-download sbl1.mbn, and userspace can then re-run kickstart.
"""

import sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: patch-mhi-alioth-fixes.py <kernel-src>", file=sys.stderr)
        return 2

    # Accept either the kernel tree root or any file inside it (the caller may
    # be another patch step that only knows about its own target file).
    arg = Path(sys.argv[1]).resolve()
    start = arg if arg.is_dir() else arg.parent
    src = None
    for cand in (start, *start.parents):
        if (cand / "drivers/bus/mhi/host/pci_generic.c").is_file():
            src = cand
            break
    if src is None:
        print(f"ERROR: no kernel tree above {arg}", file=sys.stderr)
        return 1

    pci = src / "drivers/bus/mhi/host/pci_generic.c"
    internal = src / "drivers/bus/mhi/host/internal.h"
    for p in (pci, internal):
        if not p.is_file():
            print(f"ERROR: missing {p}", file=sys.stderr)
            return 1

    # ---- Fix 1: software M3_FAST off by default -------------------------
    text = pci.read_text(encoding="utf-8")
    decl = "static bool psyche_mhi_fast_suspend_en = true;"
    done = "static bool psyche_mhi_fast_suspend_en = false;"
    if done in text:
        print("Fix 1: fast_suspend already default OFF")
    elif decl in text:
        text = text.replace(
            decl,
            "/* alioth: keep hardware M3 -- software M3_FAST dropped AMSS "
            "~3min after kickstart */\n" + done,
            1,
        )
        pci.write_text(text, encoding="utf-8")
        print("Fix 1: psyche_mhi_fast_suspend default -> false")
    else:
        print("ERROR: psyche_mhi_fast_suspend declaration not found",
              file=sys.stderr)
        return 1

    # ---- Fix 2: SBL is a legal EE to power up from ----------------------
    text = internal.read_text(encoding="utf-8")
    old = ("#define MHI_POWER_UP_CAPABLE(ee) "
           "(MHI_IN_PBL(ee) || ee == MHI_EE_AMSS)")
    new = ("/* alioth: SDX55M flashless boot parks in SBL after a modem reset;\n"
           " * refusing power-up there costs a full reboot, so allow it. */\n"
           "#define MHI_POWER_UP_CAPABLE(ee) (MHI_IN_PBL(ee) || "
           "ee == MHI_EE_SBL || \\\n"
           "\t\t\t\t   ee == MHI_EE_AMSS)")
    if "ee == MHI_EE_SBL || \\" in text:
        print("Fix 2: MHI_POWER_UP_CAPABLE already allows SBL")
    elif old in text:
        text = text.replace(old, new, 1)
        internal.write_text(text, encoding="utf-8")
        print("Fix 2: MHI_POWER_UP_CAPABLE now accepts MHI_EE_SBL")
    else:
        print("ERROR: MHI_POWER_UP_CAPABLE definition not found",
              file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
