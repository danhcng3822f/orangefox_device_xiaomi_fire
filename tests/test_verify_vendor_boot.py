import io
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import verify_vendor_boot


VENDOR_BOOT_MAGIC = b"VNDRBOOT"
HEADER_FMT = "<8sIIIII2048sI16sIIQ"
HEADER_SIZE = struct.calcsize(HEADER_FMT)  # 2112


def _align_up(val: int, align: int) -> int:
    return (val + align - 1) // align * align


def _build_cpio_newc(entries: dict[str, bytes]) -> bytes:
    """Build an uncompressed SVR4 newc (070701) CPIO archive from relpath -> content."""
    buf = io.BytesIO()
    seen_dirs: set[str] = set()

    def write_entry(name: str, mode: int, data: bytes, ino: int) -> None:
        name_bytes = name.encode("utf-8") + b"\x00"
        hdr = (
            f"070701{ino:08x}{mode:08x}0000000000000000"
            f"0000000100000000{len(data):08x}00000000"
            f"000000000000000000000000{len(name_bytes):08x}00000000"
        ).encode("ascii")
        buf.write(hdr)
        buf.write(name_bytes)
        pad_name = (4 - ((110 + len(name_bytes)) % 4)) % 4
        buf.write(b"\x00" * pad_name)
        if data:
            buf.write(data)
            pad_data = (4 - (len(data) % 4)) % 4
            buf.write(b"\x00" * pad_data)

    ino = 1
    for path_str in sorted(entries.keys()):
        parts = Path(path_str).parts
        for idx in range(1, len(parts)):
            d = "/".join(parts[:idx])
            if d not in seen_dirs:
                seen_dirs.add(d)
                write_entry(d, 0o040755, b"", ino)
                ino += 1
        write_entry(path_str, 0o100755, entries[path_str], ino)
        ino += 1

    write_entry("TRAILER!!!", 0, b"", 0)
    raw = buf.getvalue()
    pad_end = (512 - (len(raw) % 512)) % 512
    return raw + (b"\x00" * pad_end)


def _valid_ramdisk_entries() -> dict[str, bytes]:
    modules = [
        "bootprof.ko",
        "isee.ko",
        "mcDrvModule.ko",
        "mediatek-drm.ko",
        "dsi_panel-m19a-42-03-0c-dsc-vdo.ko",
    ]
    recovery_extra = [
        "xiaomi_touch.ko",
        "fts_8720.ko",
        "nt36672c_spi.ko",
        "regulator-vibrator.ko",
        "flashlights-aw3641e.ko",
    ]
    entries: dict[str, bytes] = {
        "first_stage_ramdisk/fstab.mt6768": b"/dev/block/by-name/userdata /data f2fs defaults\n",
        "lib/modules/modules.load": ("\n".join(modules) + "\n").encode("utf-8"),
        "lib/modules/modules.load.recovery": ("\n".join(modules + recovery_extra) + "\n").encode("utf-8"),
        "vendor/firmware/focaltech_8725_fw.bin": b"FW1",
        "vendor/firmware/focaltech_8725_2_fw.bin": b"FW2",
        "vendor/firmware/focaltech_ts_fw_.bin": b"FW3",
        "vendor/firmware/novatek_ts_fw.bin": b"FW4",
        "vendor/firmware/novatek_ts_mp.bin": b"FW5",
        "vendor/firmware/remoteproc_scp": b"SCP",
        "vendor/bin/teei_daemon": b"NOT_ELF",
        "vendor/bin/bp_kmsetkey_ca": b"NOT_ELF",
        "vendor/bin/hw/android.hardware.keymaster@4.1-service.beanpod": b"NOT_ELF",
        "vendor/bin/hw/android.hardware.gatekeeper-service.beanpod": b"NOT_ELF",
        "vendor/thh/ta/08030000000000000000000000000000.ta": b"TA",
        "system/bin/recovery": b"RECOVERY",
        "system/etc/recovery.fstab": b"/data f2fs\n",
        "system/etc/twrp.flags": b"/boot emmc\n",
        "init.recovery.mt6768.rc": b"import /init.recovery.usb.rc\n",
        "init.recovery.usb.rc": b"on init\n",
        "init.recovery.encryption.rc": b"on fs\n",
    }
    for mod in modules + recovery_extra:
        entries[f"lib/modules/{mod}"] = b"KO"
    return entries


def _build_vendor_boot_image(
    tmp_path: Path,
    entries: dict[str, bytes],
    *,
    header_version: int = 3,
    page_size: int = 4096,
    dtb_bytes: bytes = b"\xd0\x0d\xfe\xed" + b"\x00" * 1020,
    compress_lz4: bool = True,
    pad_total_size: int = 0,
) -> Path:
    cpio_bytes = _build_cpio_newc(entries)
    if compress_lz4:
        res = subprocess.run(["lz4", "-l", "-1", "-c"], input=cpio_bytes, capture_output=True, check=True)
        ramdisk_payload = res.stdout
    else:
        ramdisk_payload = cpio_bytes

    cmdline = b"bootopt=64S3\x00".ljust(2048, b"\x00")
    name = b"".ljust(16, b"\x00")
    header = struct.pack(
        HEADER_FMT,
        VENDOR_BOOT_MAGIC,
        header_version,
        page_size,
        0x40008000,
        0x47C08000,
        len(ramdisk_payload),
        cmdline,
        0x4BC08000,
        name,
        HEADER_SIZE,
        len(dtb_bytes),
        0x4BC08000,
    )
    img = bytearray()
    img.extend(header.ljust(_align_up(HEADER_SIZE, page_size), b"\x00"))
    img.extend(ramdisk_payload.ljust(_align_up(len(ramdisk_payload), page_size), b"\x00"))
    img.extend(dtb_bytes.ljust(_align_up(len(dtb_bytes), page_size), b"\x00"))
    if pad_total_size > len(img):
        img.extend(b"\x00" * (pad_total_size - len(img)))

    out = tmp_path / "vendor_boot.img"
    out.write_bytes(bytes(img))
    return out


def test_verify_vendor_boot_passes_on_valid_lz4_v3_image(tmp_path: Path) -> None:
    entries = _valid_ramdisk_entries()
    expected_load = tmp_path / "expected_modules.load"
    expected_load.write_bytes(entries["lib/modules/modules.load"])
    img = _build_vendor_boot_image(tmp_path, entries, compress_lz4=True)

    errors = verify_vendor_boot.verify_vendor_boot(img, expected_modules_load=expected_load)

    assert errors == []


def test_verify_vendor_boot_rejects_oversized_image(tmp_path: Path) -> None:
    entries = _valid_ramdisk_entries()
    img = _build_vendor_boot_image(
        tmp_path,
        entries,
        compress_lz4=False,
        pad_total_size=verify_vendor_boot.MAX_VENDOR_BOOT_SIZE + 4096,
    )

    errors = verify_vendor_boot.verify_vendor_boot(img)

    assert any("67108864" in err or "size" in err.lower() for err in errors)


def test_verify_vendor_boot_rejects_wrong_header_version_and_large_dtb(tmp_path: Path) -> None:
    entries = _valid_ramdisk_entries()
    img = _build_vendor_boot_image(
        tmp_path,
        entries,
        header_version=4,
        dtb_bytes=b"\xd0\x0d\xfe\xed" + b"\x00" * (2 * 1024 * 1024),
        compress_lz4=False,
    )

    errors = verify_vendor_boot.verify_vendor_boot(img)

    assert any("header_version" in err for err in errors)
    assert any("dtb" in err.lower() for err in errors)


def test_verify_vendor_boot_detects_missing_fstab_and_missing_ko_and_modified_modules_load(tmp_path: Path) -> None:
    entries = _valid_ramdisk_entries()
    expected_load = tmp_path / "expected_modules.load"
    expected_load.write_bytes(entries["lib/modules/modules.load"])

    del entries["first_stage_ramdisk/fstab.mt6768"]
    del entries["lib/modules/fts_8720.ko"]
    entries["lib/modules/modules.load"] = b"bootprof.ko\n"
    img = _build_vendor_boot_image(tmp_path, entries, compress_lz4=False)

    errors = verify_vendor_boot.verify_vendor_boot(img, expected_modules_load=expected_load)

    assert any("fstab.mt6768" in err for err in errors)
    assert any("fts_8720.ko" in err for err in errors)
    assert any("modules.load" in err for err in errors)


def test_audit_elf_dependencies_uses_readelf_to_flag_missing_shared_libs(tmp_path: Path) -> None:
    sample_elf = Path("/usr/bin/true")
    if not sample_elf.exists():
        pytest.skip("/usr/bin/true not available on host")

    root_dir = tmp_path / "ramdisk"
    bin_rel = "vendor/bin/sample_bin"
    bin_path = root_dir / bin_rel
    bin_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(sample_elf, bin_path)

    needed_proc = subprocess.run(
        ["readelf", "-d", str(bin_path)],
        env={**os.environ, "LC_ALL": "C"},
        capture_output=True,
        text=True,
        check=True,
    )
    needed = [
        line.split("[", 1)[1].split("]", 1)[0]
        for line in needed_proc.stdout.splitlines()
        if "(NEEDED)" in line and "[" in line
    ]
    assert needed, "Expected at least one DT_NEEDED library in /usr/bin/true"

    sys_lib64 = root_dir / "system/lib64"
    sys_lib64.mkdir(parents=True, exist_ok=True)
    for lib in needed[1:]:
        (sys_lib64 / lib).write_bytes(b"SO")

    missing_map = verify_vendor_boot.audit_elf_dependencies(root_dir, [bin_rel])
    assert missing_map == {bin_rel: [needed[0]]}

    (root_dir / "vendor/lib64").mkdir(parents=True, exist_ok=True)
    (root_dir / "vendor/lib64" / needed[0]).write_bytes(b"SO")
    assert verify_vendor_boot.audit_elf_dependencies(root_dir, [bin_rel]) == {bin_rel: []}
