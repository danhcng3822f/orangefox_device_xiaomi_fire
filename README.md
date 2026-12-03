# OrangeFox Recovery (`fox_16.0`) for Xiaomi Redmi 12 4G (`fire`)

Unofficial OrangeFox Recovery device tree targeting **Xiaomi Redmi 12 4G (`fire`)** running **Android 16 GKI (`vendor_boot` Header v3)** custom ROMs such as crDroid 16 with kernel `6.6.143-TigerKitty`.

> **WARNING:** Do **NOT** flash legacy Redmi 12 (`fire`) recovery images built for `boot` (Boot Header v2 / pagesize 2048) on GKI Android 15/16 ROMs, and do **NOT** flash this `vendor_boot.img` on legacy MIUI 14 / HyperOS 1 non-GKI builds. Always keep a stock `vendor_boot.img` from your installed ROM zip as a backup.

## Device & Architecture Overview

| Property | Value |
|---|---|
| Device / Codename | Xiaomi Redmi 12 4G (`fire`) |
| SoC / Architecture | MediaTek Helio G88 (`mt6768`), 64-bit only (`arm64-v8a`) |
| Boot / Recovery Layout | GKI Boot Header v3, Virtual A/B, `BOARD_MOVE_RECOVERY_RESOURCES_TO_VENDOR_BOOT := true` |
| `vendor_boot` Partition Size | `67,108,864` bytes (64 MiB, `pagesize = 4096`) |
| Display / Cutout | `1080x2460` @ 440 dpi, 90Hz, notch height `104px` |
| Touchscreen / Firmware | FocalTech (`fts_8720.ko`) + Novatek (`nt36672c_spi.ko`) embedded in `vendor_ramdisk` |
| Encryption / TEE | FBE v2 (`aes-256-xts:aes-256-cts:v2` + `inlinecrypt`) via Microtrust Beanpod (Keymaster 4.1 HIDL + Gatekeeper AIDL V1) |

## Repository Structure

This repository is kept blob-free. Binary kernel images, trimmed `dtb.img`, kernel modules (`.ko`), touchscreen firmware, and Beanpod TEE blobs are fetched automatically at build time from `crdroidandroid/android_device_xiaomi_fire-kernel` (`16.0`) and `crdroidandroid/proprietary_vendor_xiaomi_fire` (`16.0-gki`) by [`scripts/prepare_prebuilts.py`](scripts/prepare_prebuilts.py).

- `.github/workflows/build.yml` — Automated GitHub Actions build on `OrangeFox/Manifest` (`fox_16.0`) + post-build verification.
- `scripts/prepare_prebuilts.py` — Safely trims upstream `dtb.img` padding, resolves topological `.ko` dependencies into `modules.load.recovery` without altering `modules.load`, and stages Beanpod + touch firmware files.
- `scripts/verify_vendor_boot.py` — Inspects the compiled `vendor_boot.img` header, unpacks the LZ4 `vendor_ramdisk` CPIO, verifies required normal-boot and recovery files, and audits `DT_NEEDED` shared libraries for Beanpod services.

## Building via GitHub Actions

1. Open the **Actions** tab on GitHub and select **Build OrangeFox Recovery (fox_16.0)**.
2. Click **Run workflow** (choose `build_type`: `Unofficial` or `Beta`, optionally enable `create_release`).
3. Download the `vendor_boot.img` (and `OrangeFox-*.zip` if produced) along with `verify-report.txt` and `SHA256SUMS.txt` from the workflow artifacts.

## Verifying Locally Before Flashing

```bash
python3 scripts/verify_vendor_boot.py path/to/vendor_boot.img
```

## Flashing & Recovery Safety

1. Verify the downloaded `vendor_boot.img` SHA256 against `SHA256SUMS.txt` and ensure its size is `<= 67,108,864` bytes.
2. Keep the stock `vendor_boot.img` extracted from your current crDroid ROM zip handy on your PC.
3. Reboot into fastboot and flash **only** `vendor_boot` (leaving `boot` untouched):
   ```bash
   fastboot flash vendor_boot vendor_boot.img
   fastboot reboot recovery
   ```
4. If anything fails to boot (into either OrangeFox or crDroid), reboot to fastboot (`Volume Down + Power`) and restore your stock ROM image:
   ```bash
   fastboot flash vendor_boot stock_vendor_boot.img
   fastboot reboot
   ```
