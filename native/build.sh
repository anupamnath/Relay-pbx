#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
blood --version | grep -F 'blood 0.0.28 '
blood check
blood test
blood build switchcore.main --emit cdylib --release --emit-header relay.h -o librelay.so
