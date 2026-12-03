import struct
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import prepare_prebuilts


FDT_MAGIC = b"\xd0\x0d\xfe\xed"


def _make_fdt(totalsize: int, payload: bytes = b"") -> bytes:
    header = bytearray(40)
    header[0:4] = FDT_MAGIC
    struct.pack_into(">I", header, 4, totalsize)
    body = bytes(header) + payload
    if len(body) < totalsize:
        body += b"\xaa" * (totalsize - len(body))
    return body[:totalsize]


def test_trim_dtb_image_removes_trailing_padding_and_avb_footer(tmp_path: Path) -> None:
    fdt = _make_fdt(128, b"MT6768\x00")
    avb_footer = b"\x00" * 1024 + b"AVBf" + b"\x00" * 60
    dtb_path = tmp_path / "dtb.img"
    dtb_path.write_bytes(fdt + avb_footer)

    orig_size, new_size = prepare_prebuilts.trim_dtb_image(dtb_path)

    assert orig_size == 128 + 1024 + 64
    assert new_size == 128
    assert dtb_path.read_bytes() == fdt


def test_trim_dtb_image_rejects_invalid_magic(tmp_path: Path) -> None:
    dtb_path = tmp_path / "dtb.img"
    dtb_path.write_bytes(b"BAD!" + struct.pack(">I", 64) + b"\x00" * 56)

    with pytest.raises(ValueError, match="magic"):
        prepare_prebuilts.trim_dtb_image(dtb_path)


def test_trim_dtb_image_rejects_second_fdt_in_tail(tmp_path: Path) -> None:
    fdt1 = _make_fdt(64, b"ONE")
    fdt2 = _make_fdt(64, b"TWO")
    dtb_path = tmp_path / "dtb.img"
    dtb_path.write_bytes(fdt1 + b"\x00" * 16 + fdt2)

    with pytest.raises(ValueError, match="second FDT"):
        prepare_prebuilts.trim_dtb_image(dtb_path)


def test_parse_modules_dep_normalizes_basenames(tmp_path: Path) -> None:
    dep_file = tmp_path / "modules.dep"
    dep_file.write_text(
        "/vendor/lib/modules/fts_8720.ko: /vendor/lib/modules/xiaomi_touch.ko /vendor/lib/modules/scp.ko\n"
        "/lib/modules/xiaomi_touch.ko:\n",
        encoding="utf-8",
    )

    deps = prepare_prebuilts.parse_modules_dep(dep_file)

    assert deps == {
        "fts_8720.ko": ["xiaomi_touch.ko", "scp.ko"],
        "xiaomi_touch.ko": [],
    }


def test_resolve_recovery_modules_topological_order_dedup_and_existing() -> None:
    dlkm_deps = {
        "fts_8720.ko": ["xiaomi_touch.ko", "alspshub.ko"],
        "alspshub.ko": ["sensorHub.ko", "already_loaded.ko"],
        "nt36672c_spi.ko": ["xiaomi_touch.ko", "alspshub.ko"],
        "xiaomi_touch.ko": [],
    }
    ramdisk_deps = {
        "sensorHub.ko": ["scp.ko"],
        "scp.ko": [],
        "already_loaded.ko": [],
    }

    ordered = prepare_prebuilts.resolve_recovery_modules(
        targets=["fts_8720.ko", "nt36672c_spi.ko"],
        existing_load=["already_loaded.ko"],
        dlkm_deps=dlkm_deps,
        ramdisk_deps=ramdisk_deps,
    )

    assert ordered == [
        "xiaomi_touch.ko",
        "scp.ko",
        "sensorHub.ko",
        "alspshub.ko",
        "fts_8720.ko",
        "nt36672c_spi.ko",
    ]


def test_resolve_recovery_modules_detects_cycle() -> None:
    dlkm_deps = {
        "a.ko": ["b.ko"],
        "b.ko": ["a.ko"],
    }

    with pytest.raises(ValueError, match="cycle"):
        prepare_prebuilts.resolve_recovery_modules(
            targets=["a.ko"],
            existing_load=[],
            dlkm_deps=dlkm_deps,
            ramdisk_deps={},
        )


def test_stage_kernel_modules_copies_dlkm_and_preserves_normal_modules_load(tmp_path: Path) -> None:
    kernel_dir = tmp_path / "fire-kernel"
    ramdisk_dir = kernel_dir / "vendor_ramdisk"
    dlkm_dir = kernel_dir / "vendor_dlkm"
    ramdisk_dir.mkdir(parents=True)
    dlkm_dir.mkdir(parents=True)

    normal_load_bytes = b"bootprof.ko\nisee.ko\n"
    (ramdisk_dir / "modules.load").write_bytes(normal_load_bytes)
    (ramdisk_dir / "modules.load.recovery").write_text("bootprof.ko\n", encoding="utf-8")
    (ramdisk_dir / "bootprof.ko").write_bytes(b"ELF_BOOTPROF")
    (ramdisk_dir / "modules.dep").write_text("/lib/modules/bootprof.ko:\n", encoding="utf-8")

    (dlkm_dir / "dep_base.ko").write_bytes(b"ELF_BASE")
    (dlkm_dir / "fts_8720.ko").write_bytes(b"ELF_FTS")
    (dlkm_dir / "modules.dep").write_text(
        "/vendor/lib/modules/dep_base.ko: /lib/modules/bootprof.ko\n"
        "/vendor/lib/modules/fts_8720.ko: /vendor/lib/modules/dep_base.ko\n",
        encoding="utf-8",
    )

    added = prepare_prebuilts.stage_kernel_modules(
        kernel_dir,
        targets=["fts_8720.ko"],
    )

    assert added == ["dep_base.ko", "fts_8720.ko"]
    assert (ramdisk_dir / "dep_base.ko").read_bytes() == b"ELF_BASE"
    assert (ramdisk_dir / "fts_8720.ko").read_bytes() == b"ELF_FTS"
    assert (ramdisk_dir / "modules.load").read_bytes() == normal_load_bytes
    assert (ramdisk_dir / "modules.load.recovery").read_text(encoding="utf-8").splitlines() == [
        "bootprof.ko",
        "dep_base.ko",
        "fts_8720.ko",
    ]


def test_stage_kernel_modules_fails_when_ko_missing(tmp_path: Path) -> None:
    kernel_dir = tmp_path / "fire-kernel"
    ramdisk_dir = kernel_dir / "vendor_ramdisk"
    dlkm_dir = kernel_dir / "vendor_dlkm"
    ramdisk_dir.mkdir(parents=True)
    dlkm_dir.mkdir(parents=True)

    (ramdisk_dir / "modules.load").write_text("", encoding="utf-8")
    (ramdisk_dir / "modules.load.recovery").write_text("", encoding="utf-8")
    (ramdisk_dir / "modules.dep").write_text("", encoding="utf-8")
    (dlkm_dir / "modules.dep").write_text("/vendor/lib/modules/missing.ko:\n", encoding="utf-8")

    with pytest.raises(FileNotFoundError, match="missing.ko"):
        prepare_prebuilts.stage_kernel_modules(kernel_dir, targets=["missing.ko"])


def _populate_mock_vendor(vendor_dir: Path, ta_count: int = 21) -> None:
    prop = vendor_dir / "proprietary" / "vendor"
    for rel in [
        "bin/teei_daemon",
        "bin/bp_kmsetkey_ca",
        "bin/hw/android.hardware.keymaster@4.1-service.beanpod",
        "bin/hw/android.hardware.gatekeeper-service.beanpod",
        "lib64/libTEECommon.so",
        "lib64/libteei_daemon_vfs.so",
        "lib64/libthha.so",
        "lib64/libkmsetkey.so",
        "lib64/hw/kmsetkey.beanpod.so",
        "firmware/focaltech_8725_fw.bin",
        "firmware/focaltech_8725_2_fw.bin",
        "firmware/focaltech_ts_fw_.bin",
        "firmware/novatek_ts_fw.bin",
        "firmware/novatek_ts_mp.bin",
        "firmware/remoteproc_scp",
    ]:
        p = prop / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(f"BLOB:{rel}".encode("utf-8"))

    ta_dir = prop / "thh" / "ta"
    ta_dir.mkdir(parents=True, exist_ok=True)
    (ta_dir / "08030000000000000000000000000000.ta").write_bytes(b"TA_KM")
    for idx in range(1, ta_count):
        (ta_dir / f"{idx:032x}.ta").write_bytes(b"TA")
    (ta_dir / "isee_model.json").write_text("{}", encoding="utf-8")


def test_stage_vendor_blobs_copies_required_files_and_sets_permissions(tmp_path: Path) -> None:
    vendor_dir = tmp_path / "vendor"
    device_dir = tmp_path / "device"
    device_dir.mkdir(parents=True)
    _populate_mock_vendor(vendor_dir, ta_count=21)

    copied = prepare_prebuilts.stage_vendor_blobs(vendor_dir, device_dir)

    assert len(copied) >= 36
    teei = device_dir / "recovery/root/vendor/bin/teei_daemon"
    assert teei.read_bytes() == b"BLOB:bin/teei_daemon"
    assert (teei.stat().st_mode & 0o777) == 0o755
    lib = device_dir / "recovery/root/vendor/lib64/libTEECommon.so"
    assert (lib.stat().st_mode & 0o777) == 0o644
    assert (device_dir / "recovery/root/vendor/thh/ta/08030000000000000000000000000000.ta").exists()
    assert (device_dir / "recovery/root/vendor/firmware/focaltech_8725_fw.bin").exists()


def test_stage_vendor_blobs_fails_when_required_blob_missing(tmp_path: Path) -> None:
    vendor_dir = tmp_path / "vendor"
    device_dir = tmp_path / "device"
    device_dir.mkdir(parents=True)
    _populate_mock_vendor(vendor_dir, ta_count=21)
    (vendor_dir / "proprietary/vendor/firmware/novatek_ts_fw.bin").unlink()

    with pytest.raises(FileNotFoundError, match="novatek_ts_fw.bin"):
        prepare_prebuilts.stage_vendor_blobs(vendor_dir, device_dir)


def test_main_creates_dtb_dir_for_aosp_board_prebuilt_dtbimage_dir(tmp_path: Path) -> None:
    kernel_dir = tmp_path / "fire-kernel"
    ramdisk_dir = kernel_dir / "vendor_ramdisk"
    dlkm_dir = kernel_dir / "vendor_dlkm"
    dtb_dir = kernel_dir / "dtb"
    vendor_dir = tmp_path / "vendor"
    device_dir = tmp_path / "device"

    ramdisk_dir.mkdir(parents=True)
    dlkm_dir.mkdir(parents=True)
    dtb_dir.mkdir(parents=True)
    device_dir.mkdir(parents=True)

    fdt = _make_fdt(128, b"MT6768\x00")
    (kernel_dir / "dtb.img").write_bytes(fdt + b"\x00" * 512)
    (dtb_dir / "stale.dtb").write_bytes(b"STALE")

    (ramdisk_dir / "modules.load").write_text("", encoding="utf-8")
    (ramdisk_dir / "modules.load.recovery").write_text("", encoding="utf-8")
    (ramdisk_dir / "modules.dep").write_text("", encoding="utf-8")
    (dlkm_dir / "modules.dep").write_text("", encoding="utf-8")
    for mod in prepare_prebuilts.DEFAULT_RECOVERY_MODULE_TARGETS:
        (dlkm_dir / mod).write_bytes(b"ELF_MOD")

    _populate_mock_vendor(vendor_dir, ta_count=21)

    rc = prepare_prebuilts.main(
        [
            "--kernel-dir",
            str(kernel_dir),
            "--vendor-dir",
            str(vendor_dir),
            "--device-dir",
            str(device_dir),
        ]
    )

    assert rc == 0
    assert (dtb_dir / "mt6768.dtb").is_file()
    assert (dtb_dir / "mt6768.dtb").read_bytes() == fdt
    assert not (dtb_dir / "stale.dtb").exists()
