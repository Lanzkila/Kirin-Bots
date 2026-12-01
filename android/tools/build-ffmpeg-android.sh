#!/usr/bin/env bash
set -euo pipefail

# Build the maintained FFmpegKit 8.1.9 LGPL full AAR for all four Android ABIs.
# The upstream Maven artifact contains only arm64-v8a and x86_64, so this
# source-built AAR is required before Gradle can produce the complete five APKs.

ANDROID_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
NDK_VERSION="27.2.12479018"
FFMPEG_TAG="v8.1.9-lts-android"
FFMPEG_REPOSITORY="https://github.com/ffmpegkit-maintained/ffmpeg.git"
OUTPUT_DIR="$ANDROID_DIR/app/libs"
OUTPUT_AAR="$OUTPUT_DIR/ffmpeg-kit-full-4abi.aar"
VERSION_FILE="$OUTPUT_AAR.version"
WORK_DIR="$ANDROID_DIR/app/build/tmp/ffmpeg-kit-source"
SOURCE_DIR="$WORK_DIR/source"
EXPECTED_STAMP="$FFMPEG_TAG|$NDK_VERSION|armeabi-v7a,arm64-v8a,x86,x86_64"

verify_aar() {
  python3 - "$OUTPUT_AAR" <<'PY'
from zipfile import BadZipFile, ZipFile
import sys

aar = sys.argv[1]
expected = {"armeabi-v7a", "arm64-v8a", "x86", "x86_64"}
try:
    with ZipFile(aar) as archive:
        found = {
            name.split("/")[1]
            for name in archive.namelist()
            if name.startswith("jni/") and name.endswith(".so") and len(name.split("/")) >= 3
        }
except (BadZipFile, OSError) as exc:
    raise SystemExit(f"FFmpegKit AAR is unreadable: {exc}")

missing = sorted(expected - found)
if missing:
    raise SystemExit("FFmpegKit AAR is missing ABI native libraries: " + ", ".join(missing))
print("Verified FFmpegKit AAR ABIs:", ", ".join(sorted(expected)))
PY
}

if [[ -s "$OUTPUT_AAR" && -f "$VERSION_FILE" && "$(cat "$VERSION_FILE")" == "$EXPECTED_STAMP" ]]; then
  verify_aar
  echo "Using cached FFmpegKit AAR: $OUTPUT_AAR"
  exit 0
fi

ANDROID_SDK_ROOT="${ANDROID_SDK_ROOT:-${ANDROID_HOME:-}}"
if [[ -z "$ANDROID_SDK_ROOT" || ! -d "$ANDROID_SDK_ROOT" ]]; then
  echo "Android SDK was not found. Set ANDROID_SDK_ROOT or ANDROID_HOME." >&2
  exit 1
fi
ANDROID_NDK_ROOT="${ANDROID_NDK_ROOT:-$ANDROID_SDK_ROOT/ndk/$NDK_VERSION}"
if [[ ! -f "$ANDROID_NDK_ROOT/source.properties" ]]; then
  echo "Android NDK $NDK_VERSION was not found at $ANDROID_NDK_ROOT." >&2
  exit 1
fi
export ANDROID_SDK_ROOT ANDROID_NDK_ROOT

for command_name in git cmake ninja python3; do
  if ! command -v "$command_name" >/dev/null 2>&1; then
    echo "Required command is missing: $command_name" >&2
    exit 1
  fi
done

mkdir -p "$WORK_DIR" "$OUTPUT_DIR"
if [[ ! -d "$SOURCE_DIR/.git" ]]; then
  rm -rf "$SOURCE_DIR"
  git clone --depth 1 --branch "$FFMPEG_TAG" --recurse-submodules --shallow-submodules \
    "$FFMPEG_REPOSITORY" "$SOURCE_DIR"
else
  git -C "$SOURCE_DIR" fetch --depth 1 origin "refs/tags/$FFMPEG_TAG:refs/tags/$FFMPEG_TAG"
  git -C "$SOURCE_DIR" checkout --detach "$FFMPEG_TAG"
  git -C "$SOURCE_DIR" submodule update --init --recursive --depth 1
fi

FFMPEG_BUILD_DIR="$SOURCE_DIR/android-8.1-lts"
if [[ ! -x "$FFMPEG_BUILD_DIR/android.sh" ]]; then
  echo "Pinned FFmpegKit source does not contain android-8.1-lts/android.sh." >&2
  exit 1
fi

(
  cd "$FFMPEG_BUILD_DIR"
  # Keep the original LGPL codec set and Android media integration. Optional
  # extensions that fail against the current NDK/runner toolchain are omitted;
  # FFmpeg's built-in swresample remains available for audio resampling.
  if ! ./android.sh --full \
    --enable-android-media-codec \
    --enable-android-zlib \
    --disable-lib-gnutls \
    --disable-lib-tesseract \
    --disable-lib-leptonica \
    --disable-lib-snappy \
    --disable-lib-soxr \
    --disable-lib-twolame \
    --disable-lib-srt \
    --disable-lib-chromaprint; then
    echo "FFmpegKit Android build failed. Recent dependency build logs:" >&2
    while IFS= read -r logfile; do
      echo "===== $logfile =====" >&2
      tail -n 80 "$logfile" >&2
    done < <(find . -type f -name build.log -printf '%T@ %p\n' | sort -nr | head -n 3 | cut -d' ' -f2-)
    exit 1
  fi
)

SOURCE_AAR="$FFMPEG_BUILD_DIR/prebuilt/bundle-android-aar/ffmpeg-kit/ffmpeg-kit.aar"
if [[ ! -s "$SOURCE_AAR" ]]; then
  echo "FFmpegKit source build did not produce the expected AAR: $SOURCE_AAR" >&2
  exit 1
fi

if [[ -f "$SOURCE_DIR/tools/check-elf-16kb.py" ]]; then
  python3 "$SOURCE_DIR/tools/check-elf-16kb.py" "$SOURCE_AAR"
fi

TEMP_AAR="$OUTPUT_AAR.tmp"
cp "$SOURCE_AAR" "$TEMP_AAR"
mv "$TEMP_AAR" "$OUTPUT_AAR"
printf '%s' "$EXPECTED_STAMP" > "$VERSION_FILE"
verify_aar
echo "Built four-ABI FFmpegKit AAR: $OUTPUT_AAR"
