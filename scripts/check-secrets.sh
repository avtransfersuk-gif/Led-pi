#!/bin/bash
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

grep -RInE \
    --exclude-dir=.git \
    --exclude='*.example.*' \
    --exclude='check-secrets.sh' \
    '(192\.168\.[0-9]+\.[0-9]+|api[_-]?key|apikey|password|token|secret|ssid|PRIVATE KEY)' \
    "$ROOT" || true
