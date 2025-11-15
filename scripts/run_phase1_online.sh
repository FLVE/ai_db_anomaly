#!/usr/bin/env bash
set -e

# 获取脚本所在目录的父目录（项目根目录）
PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# 设置PYTHONPATH为项目根目录
export PYTHONPATH="${PROJECT_ROOT}:${PYTHONPATH}"

# 切换到项目根目录
cd "${PROJECT_ROOT}"

echo "[Phase1 Online] Project root: ${PROJECT_ROOT}"
echo "[Phase1 Online] Starting exporter on port 8080..."
python3 online/phase1_single_metric/exporter.py
