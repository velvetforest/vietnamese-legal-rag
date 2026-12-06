#!/usr/bin/env bash
# Tạo .env cho docker compose trong Codespaces. .env đã nằm trong .gitignore.
set -euo pipefail
if [ ! -f .env ]; then
  cp configs/compose.env.example .env
fi
if [ -n "${GEMINI_API_KEY:-}" ] && grep -q '^GEMINI_API_KEY=$' .env; then
  sed -i "s|^GEMINI_API_KEY=$|GEMINI_API_KEY=${GEMINI_API_KEY}|" .env
  echo "Đã điền GEMINI_API_KEY từ Codespaces secret vào .env"
else
  echo "Mở file .env và điền GEMINI_API_KEY trước khi chạy docker compose."
fi
