# OrangeFox Recovery (`fox_16.0`, `vendor_boot` v3) for Xiaomi Redmi 12 4G (`fire`) — Execution Plan

> **Goal:** Create the public GitHub repository `danhcng3822f/orangefox_device_xiaomi_fire` at `/home/danhluong/Dự án/orangefox_device_xiaomi_fire` containing a complete, clean OrangeFox `fox_16.0` (`vendor_boot` Header v3) device tree for Redmi 12 4G (`fire`) running crDroid Android 16 + kernel `6.6.143-TigerKitty`, TDD-verified prebuilt preparation & image verification Python tools, and a GitHub Actions CI workflow that builds and verifies `vendor_boot.img` + `OrangeFox-*.zip`, then push and trigger the first CI build.

---

## Global Constraints (Verified Against Live Device & Upstream Repos)

- **Target device:** Xiaomi Redmi 12 4G (`fire`), MediaTek `mt6768`, 64-bit only (`arm64-v8a`), `PRODUCT_SHIPPING_API_LEVEL := 33`, Virtual A/B.
- **Boot / Recovery architecture:** GKI Kernel `6.6.143-TigerKitty`, **Boot Header v3**, `BOARD_KERNEL_PAGESIZE := 4096`, `BOARD_MOVE_RECOVERY_RESOURCES_TO_VENDOR_BOOT := true`, `BOARD_RAMDISK_USE_LZ4 := true`.
- **Partition sizes:** `vendor_boot` = **`67108864` bytes (64 MB)** (hard ceiling!), `boot` = `134217728` (128 MB), `dtbo` = `8388608` (8 MB), `super` = `9130336256`, `mediatek_dynamic_partitions` = `9126141952`.
- **Normal boot preservation (CRITICAL):** On Header v3 `vendor_boot`, normal crDroid Android boot shares the same `vendor_ramdisk` with recovery. The ramdisk MUST include `/first_stage_ramdisk/fstab.mt6768` (exact copy of crDroid 16's `fstab.mt6768`) AND keep `/lib/modules/modules.load` **100% unmodified** from `fire-kernel/vendor_ramdisk/modules.load`. Extra recovery-only modules go ONLY into `/lib/modules/modules.load.recovery`.
- **DTB trimming:** `crdroidandroid/android_device_xiaomi_fire-kernel` (`16.0`) `dtb.img` is 31.91 MB of trailing zero padding + old `AVBf` footer after a single 154 KB (`0x267e8` = `157672` bytes) FDT. Must be safely trimmed to its exact FDT `totalsize` after verifying magic `0xd00dfeed` and verifying NO second `0xd00dfeed` FDT exists in the remainder.
- **Touchscreen & peripherals:** `fts_8720.ko`, `nt36672c_spi.ko`, `xiaomi_touch.ko`, `regulator-vibrator.ko`, `flashlight.ko`, `flashlights-aw3641e.ko` + all transitive deps from `vendor_dlkm/modules.dep` (~30 `.ko`, ~5.5 MB uncompressed) must be added to `vendor_ramdisk/` and appended topologically to `modules.load.recovery`. Plus touchscreen firmware `.bin` files (`focaltech_8725_fw.bin`, `focaltech_8725_2_fw.bin`, `focaltech_ts_fw_.bin`, `novatek_ts_fw.bin`, `novatek_ts_mp.bin`) and `remoteproc_scp` must be placed in `recovery/root/vendor/firmware/`.
- **Encryption (FBE v2 + Beanpod):** `/metadata` mounts from `/dev/block/by-name/md_udc` (`ext4`), NOT `metadata`. `/data` is `f2fs` with `inlinecrypt` and `fileencryption=aes-256-xts:aes-256-cts:v2` (**NO `wrappedkey`**!). TEE is Microtrust Beanpod: `teei_daemon`, `bp_kmsetkey_ca`, `android.hardware.keymaster@4.1-service.beanpod` (HIDL 4.0/4.1), `android.hardware.gatekeeper-service.beanpod` (AIDL V1), `libTEECommon.so`, `libteei_daemon_vfs.so`, `libthha.so`, `libkmsetkey.so`, `hw/kmsetkey.beanpod.so`, and all 21 files in `vendor/thh/ta/`.
- **Hardware UI/LEDs:** `1080x2460`, `440 dpi`, 90Hz; `OF_SCREEN_H := 2460`, `OF_STATUS_H := 104`, `OF_STATUS_INDENT_LEFT := 110`, `OF_STATUS_INDENT_RIGHT := 110`, `OF_CLOCK_POS := 1`, `OF_MAINTAINER := danhcng3822f`; backlight `/sys/class/leds/lcd-backlight/brightness` (`max=2047`); flashlight `/sys/class/leds/torch-light0` & `/sys/class/leds/flashlight`; USB controller `musb-hdrc` with `write /sys/module/musb_hdrc/parameters/kernel_init_done 1` on `early-init`.
- **OrangeFox rule:** NEVER place `FOX_*` or `OF_*` variables inside `BoardConfig.mk` — they belong strictly in `fox_fire.mk`.
- **Clean git repo:** Commit ONLY source configs, scripts, docs, tests, and workflows (NO proprietary binaries or `.ko` files in git; `.gitignore` must ignore staged prebuilts/blobs).
- **Local repo & GitHub:** Directory `/home/danhluong/Dự án/orangefox_device_xiaomi_fire`; public GitHub repo `danhcng3822f/orangefox_device_xiaomi_fire`; repo-local git config `user.name = "danhcng3822f"` and `user.email = "215089747+danhcng3822f@users.noreply.github.com"`.

---

## Review Focus (5 Failure Modes to Pin with Tests & Verification)

1. **Multi-DTB silent truncation:** If upstream `dtb.img` ever changes to contain a second concatenated FDT (`0xd00dfeed`), trimming to the first FDT would break boot — `prepare_prebuilts.py` must scan the tail and raise an error if another FDT header appears.
2. **Broken normal crDroid boot:** Accidental modification of `vendor_ramdisk/modules.load` or omission of `first_stage_ramdisk/fstab.mt6768` breaks normal Android boot — tests and `verify_vendor_boot.py` must assert `modules.load` byte-for-byte unchanged and `first_stage_ramdisk/fstab.mt6768` present.
3. **Out-of-order or missing `.ko` dependencies:** Loading `fts_8720.ko` before `xiaomi_touch.ko`/`alspshub.ko`/`scp.ko` causes `insmod` failure — `prepare_prebuilts.py` must topologically resolve `modules.dep` across both `vendor_dlkm` and `vendor_ramdisk` and fail on any missing `.ko`.
4. **Missing shared library (`DT_NEEDED`) for Beanpod binaries in recovery ramdisk:** If any `.so` required by `teei_daemon`, `bp_kmsetkey_ca`, `keymaster@4.1-service.beanpod`, or `gatekeeper-service.beanpod` is absent from the unpacked ramdisk, decryption silently fails — `verify_vendor_boot.py` must audit `DT_NEEDED` for all 4 binaries against `system/lib64`, `vendor/lib64`, and `vendor/lib64/hw` in the compiled `vendor_boot.img`.
5. **Partition size overflow (`> 64 MB`) or wrong Boot Header version:** `verify_vendor_boot.py` must parse the `VNDRBOOT` binary header and fail if `file_size > 67108864`, `header_version != 3`, `page_size != 4096`, or `dtb_size > 1048576`.

---

## Ordered Execution Steps

### Step 1: Initialize Repository, Docs & `.gitignore`
1. Create directory `/home/danhluong/Dự án/orangefox_device_xiaomi_fire` and run `git init -b main`.
2. Set repo-local git identity (`user.name`, `user.email`).
3. Create `.gitignore`.
4. Save design doc (`docs/superpowers/specs/2026-12-03-orangefox-fire-design.md`), this plan (`docs/superpowers/plans/2026-12-03-orangefox-fire-plan.md`), and `README.md`.
5. Commit: `docs: initialize repo with design spec, plan, and README`.

### Step 2: TDD — Implement `scripts/prepare_prebuilts.py`
- Write failing tests in `tests/test_prepare_prebuilts.py`.
- Verify RED.
- Implement `scripts/prepare_prebuilts.py` (`trim_dtb_image`, `parse_modules_dep`, `resolve_recovery_modules`, `stage_kernel_modules`, `stage_vendor_blobs`, `main`).
- Verify GREEN.
- Commit: `feat(scripts): add prepare_prebuilts.py with TDD unit tests`.

### Step 3: TDD — Implement `scripts/verify_vendor_boot.py`
- Write failing tests in `tests/test_verify_vendor_boot.py`.
- Verify RED.
- Implement `scripts/verify_vendor_boot.py` (`parse_vendor_boot_header`, `extract_vendor_ramdisk`, `audit_elf_dependencies`, `verify_vendor_boot`, `main`).
- Verify GREEN.
- Commit: `feat(scripts): add verify_vendor_boot.py with TDD unit tests`.

### Step 4: Create OrangeFox `fox_16.0` Device Tree Files
- `AndroidProducts.mk`, `twrp_fire.mk`, `fox_fire.mk`, `BoardConfig.mk`, `device.mk`, `board-info.txt`, `system.prop`, `vendor.prop`, `rootdir/etc/fstab.mt6768`, `recovery/root/...`.
- Validate XMLs, validate zero `FOX_`/`OF_` in `BoardConfig.mk`, run live integration dry-run of `prepare_prebuilts.py` against upstream crDroid repos in `/tmp/ofox_dryrun`, clean up `/tmp/ofox_dryrun`.
- Commit: `feat(device): add OrangeFox fox_16.0 vendor_boot device tree for Xiaomi fire`.

### Step 5: Create GitHub Actions Workflow `.github/workflows/build.yml`
- Write `.github/workflows/build.yml` covering disk cleanup, `/mnt/out`, `fox_16.0` shallow sync, `prepare_prebuilts.py`, `.repo` cleanup, `mka adbd vendorbootimage`, `verify_vendor_boot.py`, artifact upload, and optional release.
- Validate YAML & run full test suite.
- Commit: `ci: add GitHub Actions workflow for OrangeFox fox_16.0 build and verification`.

### Step 6: Create Public GitHub Repo, Push, and Trigger First CI Build
- `gh repo create danhcng3822f/orangefox_device_xiaomi_fire --public --source=. --remote=origin --push ...`
- Trigger `build.yml` via `gh workflow run`, watch build progress, and verify outputs (or hand back via `enter_plan_mode` if CI hits a blocker).
