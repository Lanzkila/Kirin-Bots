#!/usr/bin/env bash
set -euo pipefail

# Build Discord's official libdave-jvm JNI bindings for the selected Android ABIs.
# The upstream JNI target only needs Android's jni.h; linking a desktop JVM is invalid
# when building an Android shared library, so the CMake patch below supplies an
# interface-only JNI target for Android builds.
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUTPUT_DIR="${1:-$ROOT_DIR/app/build/generated/dave-jniLibs}"
LIBDAVE_VERSION="0.2.0"
NDK_VERSION="27.2.12479018"
SDK_ROOT="${ANDROID_SDK_ROOT:-${ANDROID_HOME:-}}"
NDK_ROOT="${ANDROID_NDK_HOME:-${ANDROID_NDK:-}}"

if [[ -z "$NDK_ROOT" && -n "$SDK_ROOT" ]]; then
  NDK_ROOT="$SDK_ROOT/ndk/$NDK_VERSION"
fi
if [[ -z "$NDK_ROOT" || ! -f "$NDK_ROOT/build/cmake/android.toolchain.cmake" ]]; then
  echo "Android NDK $NDK_VERSION was not found. Set ANDROID_NDK_HOME or ANDROID_SDK_ROOT." >&2
  exit 1
fi

ABI_CSV="${2:-arm64-v8a,x86_64}"
IFS=',' read -r -a ABIS <<< "$ABI_CSV"
if [[ ${#ABIS[@]} -eq 0 ]]; then
  echo "At least one Android ABI must be specified." >&2
  exit 1
fi
for ABI in "${ABIS[@]}"; do
  case "$ABI" in
    armeabi-v7a|arm64-v8a|x86|x86_64) ;;
    *)
      echo "Unsupported Android ABI: $ABI" >&2
      exit 1
      ;;
  esac
done

CMAKE_BIN="$(command -v cmake || true)"
if [[ -n "$SDK_ROOT" && -x "$SDK_ROOT/cmake/3.31.0/bin/cmake" ]]; then
  CMAKE_BIN="$SDK_ROOT/cmake/3.31.0/bin/cmake"
fi
NINJA_BIN="$(command -v ninja || true)"
if [[ -z "$CMAKE_BIN" || -z "$NINJA_BIN" ]]; then
  echo "CMake 3.26+ and Ninja are required to build Android libdave." >&2
  exit 1
fi

HOST_TAG="linux-x86_64"
case "$(uname -s)" in
  Linux) HOST_TAG="linux-x86_64" ;;
  Darwin)
    if [[ "$(uname -m)" == "arm64" ]]; then HOST_TAG="darwin-arm64"; else HOST_TAG="darwin-x86_64"; fi
    ;;
  *)
    echo "Unsupported native build host: $(uname -s). Use Linux or macOS." >&2
    exit 1
    ;;
esac

LLVM_BIN="$NDK_ROOT/toolchains/llvm/prebuilt/$HOST_TAG/bin"
LLVM_STRIP="$LLVM_BIN/llvm-strip"
if [[ ! -x "$LLVM_STRIP" ]]; then
  echo "Android NDK llvm-strip was not found: $LLVM_STRIP" >&2
  exit 1
fi

WORK_DIR="$ROOT_DIR/app/build/tmp/libdave-jvm-$LIBDAVE_VERSION"
SOURCE_DIR="$WORK_DIR/source"
ARCHIVE="$WORK_DIR/libdave-jvm-$LIBDAVE_VERSION.tar.gz"
BUILD_ROOT="$WORK_DIR/build"
mkdir -p "$WORK_DIR"
case "$OUTPUT_DIR" in
  "$ROOT_DIR/app/build/"*) ;;
  *)
    echo "Refusing to clear DAVE output outside android/app/build: $OUTPUT_DIR" >&2
    exit 1
    ;;
esac
rm -rf "$OUTPUT_DIR"
mkdir -p "$OUTPUT_DIR"

if [[ ! -f "$ARCHIVE" ]]; then
  curl --fail --location --retry 3 --silent --show-error \
    "https://github.com/KyokoBot/libdave-jvm/archive/refs/tags/$LIBDAVE_VERSION.tar.gz" \
    --output "$ARCHIVE"
fi

if [[ ! -f "$SOURCE_DIR/natives/CMakeLists.txt" ]]; then
  rm -rf "$SOURCE_DIR"
  mkdir -p "$SOURCE_DIR"
  tar -xzf "$ARCHIVE" --strip-components=1 -C "$SOURCE_DIR"
fi

BORINGSSL_INCLUDE="$SOURCE_DIR/natives/boringssl/include"
if [[ ! -f "$BORINGSSL_INCLUDE/openssl/is_boringssl.h" ]]; then
  echo "Vendored BoringSSL headers are incomplete: $BORINGSSL_INCLUDE/openssl/is_boringssl.h is missing." >&2
  exit 1
fi

CMAKE_LIST="$SOURCE_DIR/natives/CMakeLists.txt"
JNI_UTILS="$SOURCE_DIR/natives/src/main/cpp/jni_utils.h"
python3 - "$JNI_UTILS" <<'PY'
from pathlib import Path
import sys

path = Path(sys.argv[1])
source = path.read_text(encoding="utf-8")
old = "jvm_->AttachCurrentThread(reinterpret_cast<void **>(&env_), nullptr)"
new = "jvm_->AttachCurrentThread(&env_, nullptr)"
if old not in source:
    if new not in source:
        raise SystemExit("Could not locate the upstream JNI AttachCurrentThread call.")
else:
    path.write_text(source.replace(old, new, 1), encoding="utf-8")
PY

BIND_SESSION="$SOURCE_DIR/natives/src/main/cpp/bind_session.cpp"
python3 - "$BIND_SESSION" <<'PY'
from pathlib import Path
import sys

path = Path(sys.argv[1])
source = path.read_text(encoding="utf-8")

old_context = '''const char *sessionContextStorage() {
  static const std::string *storage = new std::string();
  return storage->c_str();
}
'''
new_context = '''#if !defined(__ANDROID__)
const char *sessionContextStorage() {
  static const std::string *storage = new std::string();
  return storage->c_str();
}
#endif
'''
if old_context not in source:
    if new_context not in source:
        raise SystemExit("Could not locate libdave sessionContextStorage() block.")
else:
    source = source.replace(old_context, new_context, 1)

old_signature = '''kyoko_dave_session *
kyoko_dave_session_create(const char *auth_session_id,
                          kyoko_dave_mls_failure_callback callback,
'''
new_signature = '''kyoko_dave_session *
kyoko_dave_session_create(mls::KeyPairContextType context,
                          const char *auth_session_id,
                          kyoko_dave_mls_failure_callback callback,
'''
if old_signature not in source:
    raise SystemExit("Could not locate kyoko_dave_session_create signature.")
source = source.replace(old_signature, new_signature, 1)

old_create = '''  auto session = mls::CreateSession(
      static_cast<mls::KeyPairContextType>(sessionContextStorage()),
      auth_session_id != nullptr ? std::string(auth_session_id) : std::string(),
'''
new_create = '''  auto session = mls::CreateSession(
      context,
      auth_session_id != nullptr ? std::string(auth_session_id) : std::string(),
'''
if old_create not in source:
    raise SystemExit("Could not locate mls::CreateSession call.")
source = source.replace(old_create, new_create, 1)

old_call = '''  auto session = kyoko_dave_session_create(
      authStr.get(), wrapper != nullptr ? JvmMLSFailureCallback : nullptr,
      wrapper, wrapper != nullptr ? deleteCallbackWrapper : nullptr);
'''
new_call = '''#if defined(__ANDROID__)
  auto session = kyoko_dave_session_create(
      env, authStr.get(), wrapper != nullptr ? JvmMLSFailureCallback : nullptr,
      wrapper, wrapper != nullptr ? deleteCallbackWrapper : nullptr);
#else
  auto session = kyoko_dave_session_create(
      sessionContextStorage(), authStr.get(),
      wrapper != nullptr ? JvmMLSFailureCallback : nullptr, wrapper,
      wrapper != nullptr ? deleteCallbackWrapper : nullptr);
#endif
'''
if old_call not in source:
    raise SystemExit("Could not locate JNI daveSessionCreate call.")
source = source.replace(old_call, new_call, 1)

path.write_text(source, encoding="utf-8")
PY

python3 - "$CMAKE_LIST" <<'PY'
from pathlib import Path
import sys

path = Path(sys.argv[1])
source = path.read_text(encoding="utf-8")
old = '''find_package(JNI)
if(NOT JNI_FOUND)
  message(FATAL_ERROR "JNI not found - did you forget to set JAVA_HOME?")
endif()
'''
new = '''if(ANDROID)
  # Android ART provides JNI symbols at runtime. Do not link a host desktop JVM.
  add_library(JNI::JNI INTERFACE IMPORTED)
else()
  find_package(JNI)
  if(NOT JNI_FOUND)
    message(FATAL_ERROR "JNI not found - did you forget to set JAVA_HOME?")
  endif()
endif()
'''
if old not in source:
    if new not in source:
        raise SystemExit("Could not locate the upstream JNI CMake block; refusing an unsafe patch.")
else:
    path.write_text(source.replace(old, new, 1), encoding="utf-8")
PY

for ABI in "${ABIS[@]}"; do
  BUILD_DIR="$BUILD_ROOT/$ABI"
  DEST_DIR="$OUTPUT_DIR/$ABI"
  mkdir -p "$DEST_DIR"

  echo "Building libdave-jvm $LIBDAVE_VERSION for Android $ABI..."
  "$CMAKE_BIN" -S "$SOURCE_DIR/natives" -B "$BUILD_DIR" -G Ninja \
    -DCMAKE_MAKE_PROGRAM="$NINJA_BIN" \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_TOOLCHAIN_FILE="$NDK_ROOT/build/cmake/android.toolchain.cmake" \
    -DANDROID_ABI="$ABI" \
    -DANDROID_PLATFORM=android-26 \
    -DANDROID_STL=c++_static \
    -DREQUIRE_BORINGSSL=ON \
    -DOPENSSL_ROOT_DIR="$SOURCE_DIR/natives/boringssl" \
    -DOPENSSL_INCLUDE_DIR="$BORINGSSL_INCLUDE" \
    -DBORINGSSL_INCLUDE_DIR="$BORINGSSL_INCLUDE" \
    -DDISABLE_PQ=ON \
    -DDISABLE_GREASE=ON \
    -DTESTING=OFF \
    -DBUILD_TESTING=OFF \
    -DCMAKE_INTERPROCEDURAL_OPTIMIZATION=OFF

  "$CMAKE_BIN" --build "$BUILD_DIR" --target dave-jvm --config Release --parallel 2
  LIBRARY="$BUILD_DIR/libdave-jvm.so"
  if [[ ! -s "$LIBRARY" ]]; then
    echo "Native DAVE library was not produced for $ABI." >&2
    exit 1
  fi
  cp "$LIBRARY" "$DEST_DIR/libdave-jvm.so"
  "$LLVM_STRIP" --strip-debug "$DEST_DIR/libdave-jvm.so"
  echo "Created $DEST_DIR/libdave-jvm.so ($(du -h "$DEST_DIR/libdave-jvm.so" | cut -f1))"
done
