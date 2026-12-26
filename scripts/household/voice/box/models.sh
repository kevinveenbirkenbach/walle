#!/usr/bin/env bash
set -uo pipefail
# Param: $1 - folder the models are kept in

models="${1:?usage: models.sh <folder for the models>}"
release=https://github.com/k2-fsa/sherpa-onnx/releases/download
work="$(mktemp -d)" || exit 1
trap 'rm -rf "$work"' EXIT

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

# Param: $1 - path of the file below the releases of sherpa-onnx
# Param: $2 - its SHA-256
fetch() {
  curl --retry 3 --retry-all-errors --fail --silent --show-error --location --max-time 900 --output "$work/file" "$release/$1" \
    || fail "$1 could not be downloaded from github.com"
  printf '%s  %s\n' "$2" "$work/file" | sha256sum --check --quiet || fail "$1 is not the file this version was tested with"
}

# Param: $1 - path of the archive below the releases of sherpa-onnx
# Param: $2 - its SHA-256
# Param: $3 - folder below the models that gets its files
unpack() {
  [ ! -d "$models/$3" ] || return 0
  fetch "$1" "$2"
  rm -rf "$models/.$3"
  install -d -m 0755 "$models/.$3" || fail "cannot create $models/.$3"
  tar --extract --bzip2 --no-same-owner --strip-components 1 --file "$work/file" --directory "$models/.$3" || fail "$1 cannot be unpacked"
  sync --file-system "$models/.$3" || fail "cannot write $models/.$3"
  mv "$models/.$3" "$models/$3" || fail "cannot create $models/$3"
}

install -d -m 0755 "$models" || fail "cannot create $models"
unpack kws-models/sherpa-onnx-kws-zipformer-zh-en-3M-2025-12-20.tar.bz2 \
  68447f4fbc67e70eee3a93961f36e81e98f47aef73ce7e7ca00885c6cd3616a6 wake
unpack tts-models/vits-piper-de_DE-thorsten-medium.tar.bz2 \
  50487d9c95fdf2191f31d2588569381063ba1591dcd4c7d4bdd30f12b2191714 de
if [ ! -f "$models/silero_vad.onnx" ]; then
  fetch asr-models/silero_vad.onnx 9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6
  install -m 0644 "$work/file" "$models/.silero_vad.onnx" || fail "cannot write $models/.silero_vad.onnx"
  sync "$models/.silero_vad.onnx" || fail "cannot write $models/.silero_vad.onnx"
  mv "$models/.silero_vad.onnx" "$models/silero_vad.onnx" || fail "cannot write $models/silero_vad.onnx"
fi
