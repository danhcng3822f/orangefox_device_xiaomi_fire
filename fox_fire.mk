# Copyright (C) 2026 The OrangeFox Recovery Project
# SPDX-License-Identifier: GPL-3.0-only

# Maintainer
OF_MAINTAINER := danhcng3822f

# Screen & notch geometry (1080x2460, top punch-hole 104px, corner radius 110px)
OF_SCREEN_H := 2460
OF_STATUS_H := 104
OF_STATUS_INDENT_LEFT := 110
OF_STATUS_INDENT_RIGHT := 110
OF_ALLOW_DISABLE_NAVBAR := 0
OF_CLOCK_POS := 1
OF_OPTIONS_LIST_NUM := 9

# Quick backup list
OF_QUICK_BACKUP_LIST := /boot;/vendor_boot;/dtbo;/persist_image;

# Flashlight & LEDs (aw3641e)
OF_FL_PATH1 := /sys/class/leds/torch-light0
OF_FL_PATH2 := /sys/class/leds/flashlight
OF_USE_GREEN_LED := 0

# Security
OF_ADVANCED_SECURITY := 1

# Virtual A/B & vendor_boot v3 layout
FOX_VIRTUAL_AB_DEVICE := 1
FOX_VENDOR_BOOT_RECOVERY := 1
OF_VAB_ORS_WIPE_DATA_IS_FORMAT := 1
OF_ENABLE_ALL_PARTITION_TOOLS := 1

# Workarounds
OF_LOOP_DEVICE_ERRORS_TO_LOG := 1
OF_NO_TREBLE_COMPATIBILITY_CHECK := 1
OF_USE_LEGACY_TIME_FIXUP := 1

# Data & Metadata (F2FS, no wrappedkey)
OF_WIPE_METADATA_AFTER_DATAFORMAT := 1
OF_FORCE_DATA_FORMAT_F2FS := 1
OF_UNBIND_SDCARD_F2FS := 1
OF_USE_DMCTL := 1

# AIDL Boot Control & Addons
OF_USE_AIDL_BOOT_CONTROL := 1
OF_ENABLE_FRP_ADDON := 1
