#!/usr/bin/env python3
"""Prepare trimmed DTB, recovery kernel modules, and Beanpod/touch blobs for Redmi 12 (fire)."""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import struct
from typing import Iterable

FDT_MAGIC_BYTES = b"\xd0\x0d\xfe\xed"

DEFAULT_RECOVERY_MODULE_TARGETS: list[str] = [
    "xiaomi_touch.ko",
    "fts_8720.ko",
    "nt36672c_spi.ko",
    "regulator-vibrator.ko",
    "flashlight.ko",
    "flashlights-aw3641e.ko",
]

BEANPOD_EXECUTABLES: tuple[str, ...] = (
    "bin/teei_daemon",
    "bin/bp_kmsetkey_ca",
    "bin/hw/android.hardware.keymaster@4.1-service.beanpod",
    "bin/hw/android.hardware.gatekeeper-service.beanpod",
)

BEANPOD_LIBRARIES: tuple[str, ...] = (
    "lib64/libTEECommon.so",
    "lib64/libteei_daemon_vfs.so",
    "lib64/libthha.so",
    "lib64/libkmsetkey.so",
    "lib64/hw/kmsetkey.beanpod.so",
)

FIRMWARE_FILES: tuple[str, ...] = (
    "firmware/focaltech_8725_fw.bin",
    "firmware/focaltech_8725_2_fw.bin",
    "firmware/focaltech_ts_fw_.bin",
    "firmware/novatek_ts_fw.bin",
    "firmware/novatek_ts_mp.bin",
    "firmware/remoteproc_scp",
)

REQUIRED_KEYMASTER_TA = "08030000000000000000000000000000.ta"
MIN_TA_COUNT = 15


def trim_dtb_image(dtb_path: Path, out_path: Path | None = None) -> tuple[int, int]:
    """Trim trailing zero-padding and AVB footer from a single-FDT dtb.img."""
    data = dtb_path.read_bytes()
    if len(data) < 8 or data[:4] != FDT_MAGIC_BYTES:
        raise ValueError(f"Invalid FDT magic in {dtb_path}")

    totalsize = struct.unpack(">I", data[4:8])[0]
    if totalsize <= 0 or totalsize > len(data):
        raise ValueError(f"Invalid FDT totalsize {totalsize} in {dtb_path} (file size {len(data)})")

    tail = data[totalsize:]
    if FDT_MAGIC_BYTES in tail:
        raise ValueError(f"Unexpected second FDT header found in tail of {dtb_path}")

    dest = out_path if out_path is not None else dtb_path
    dest.write_bytes(data[:totalsize])
    return len(data), totalsize


def parse_modules_dep(dep_path: Path) -> dict[str, list[str]]:
    """Parse a kernel modules.dep file into basename -> [dependency basenames]."""
    deps: dict[str, list[str]] = {}
    for raw_line in dep_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or ":" not in line:
            continue
        target_str, dep_str = line.split(":", 1)
        mod_name = Path(target_str.strip()).name
        dep_names = [Path(tok).name for tok in dep_str.split() if tok.strip()]
        deps[mod_name] = dep_names
    return deps


def resolve_recovery_modules(
    targets: list[str],
    existing_load: list[str],
    dlkm_deps: dict[str, list[str]],
    ramdisk_deps: dict[str, list[str]],
) -> list[str]:
    """Topologically resolve module dependencies (deps first), excluding existing_load."""
    existing_set = {m.strip() for m in existing_load if m.strip()}
    resolved: list[str] = []
    seen_resolved: set[str] = set()
    visiting: set[str] = set()
    visited: set[str] = set()

    def get_deps(mod: str) -> list[str]:
        if mod in dlkm_deps:
            return dlkm_deps[mod]
        if mod in ramdisk_deps:
            return ramdisk_deps[mod]
        return []

    def dfs(mod: str) -> None:
        if mod in visiting:
            raise ValueError(f"Dependency cycle detected involving {mod}")
        if mod in visited:
            return
        visiting.add(mod)
        for dep in get_deps(mod):
            dfs(dep)
        visiting.remove(mod)
        visited.add(mod)
        if mod not in existing_set and mod not in seen_resolved:
            seen_resolved.add(mod)
            resolved.append(mod)

    for target in targets:
        dfs(target)
    return resolved


def stage_kernel_modules(
    kernel_dir: Path,
    targets: list[str] = DEFAULT_RECOVERY_MODULE_TARGETS,
) -> list[str]:
    """Stage extra recovery modules from vendor_dlkm into vendor_ramdisk without changing modules.load."""
    ramdisk_dir = kernel_dir / "vendor_ramdisk"
    dlkm_dir = kernel_dir / "vendor_dlkm"

    normal_load_path = ramdisk_dir / "modules.load"
    recovery_load_path = ramdisk_dir / "modules.load.recovery"
    normal_load_snapshot = normal_load_path.read_bytes()

    existing_recovery = [
        line.strip()
        for line in recovery_load_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    dlkm_deps = parse_modules_dep(dlkm_dir / "modules.dep")
    ramdisk_deps = parse_modules_dep(ramdisk_dir / "modules.dep")

    to_add = resolve_recovery_modules(targets, existing_recovery, dlkm_deps, ramdisk_deps)

    for mod in to_add:
        dest = ramdisk_dir / mod
        if not dest.exists():
            src = dlkm_dir / mod
            if not src.exists():
                raise FileNotFoundError(f"Required kernel module not found in vendor_ramdisk or vendor_dlkm: {mod}")
            shutil.copy2(src, dest)

    updated_lines = existing_recovery + to_add
    recovery_load_path.write_text("\n".join(updated_lines) + ("\n" if updated_lines else ""), encoding="utf-8")

    if normal_load_path.read_bytes() != normal_load_snapshot:
        raise RuntimeError("modules.load was unexpectedly modified!")

    return to_add


def _copy_blob_list(prop_vendor: Path, dst_vendor: Path, rel_paths: Iterable[str], mode: int) -> list[Path]:
    copied: list[Path] = []
    for rel in rel_paths:
        src = prop_vendor / rel
        if not src.is_file():
            raise FileNotFoundError(f"Required vendor blob not found: {src}")
        dst = dst_vendor / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        dst.chmod(mode)
        copied.append(dst)
    return copied


def stage_vendor_blobs(vendor_dir: Path, device_dir: Path) -> list[Path]:
    """Stage Beanpod TEE binaries, libs, TAs, and touchscreen firmware into recovery/root/vendor."""
    prop_vendor = vendor_dir / "proprietary" / "vendor"
    dst_vendor = device_dir / "recovery" / "root" / "vendor"

    copied: list[Path] = []
    copied.extend(_copy_blob_list(prop_vendor, dst_vendor, BEANPOD_EXECUTABLES, 0o755))
    copied.extend(_copy_blob_list(prop_vendor, dst_vendor, BEANPOD_LIBRARIES, 0o644))
    copied.extend(_copy_blob_list(prop_vendor, dst_vendor, FIRMWARE_FILES, 0o644))

    ta_src_dir = prop_vendor / "thh" / "ta"
    if not ta_src_dir.is_dir():
        raise FileNotFoundError(f"Missing Beanpod TA directory: {ta_src_dir}")

    ta_entries = sorted(p for p in ta_src_dir.iterdir() if p.is_file())
    ta_files = [p for p in ta_entries if p.suffix == ".ta"]
    if len(ta_files) < MIN_TA_COUNT:
        raise FileNotFoundError(f"Expected at least {MIN_TA_COUNT} .ta files in {ta_src_dir}, found {len(ta_files)}")
    if not (ta_src_dir / REQUIRED_KEYMASTER_TA).is_file():
        raise FileNotFoundError(f"Missing required Keymaster TA: {ta_src_dir / REQUIRED_KEYMASTER_TA}")

    ta_dst_dir = dst_vendor / "thh" / "ta"
    ta_dst_dir.mkdir(parents=True, exist_ok=True)
    for src in ta_entries:
        dst = ta_dst_dir / src.name
        shutil.copy2(src, dst)
        dst.chmod(0o644)
        copied.append(dst)

    return copied


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prepare prebuilt kernel, modules, and vendor blobs for Redmi 12 (fire)")
    parser.add_argument("--kernel-dir", type=Path, required=True, help="Path to device/xiaomi/fire-kernel")
    parser.add_argument("--vendor-dir", type=Path, required=True, help="Path to proprietary_vendor_xiaomi_fire")
    parser.add_argument("--device-dir", type=Path, required=True, help="Path to device/xiaomi/fire")
    args = parser.parse_args(argv)

    dtb_path = args.kernel_dir / "dtb.img"
    orig_sz, trimmed_sz = trim_dtb_image(dtb_path)
    dtb_dir = args.kernel_dir / "dtb"
    if dtb_dir.exists():
        shutil.rmtree(dtb_dir)
    dtb_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(dtb_path, dtb_dir / "mt6768.dtb")
    added_modules = stage_kernel_modules(args.kernel_dir)
    staged_blobs = stage_vendor_blobs(args.vendor_dir, args.device_dir)

    print(
        f"Prepared prebuilts: dtb.img {orig_sz} -> {trimmed_sz} bytes | "
        f"staged {len(added_modules)} recovery modules | "
        f"staged {len(staged_blobs)} vendor blobs"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
