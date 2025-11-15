#!/usr/bin/env bash
#
# Phase 3 在线服务：多实例AI异常检测与Prometheus指标暴露
#
# 用法:
#   bash scripts/run_phase3_online.sh
#

set -e

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PYTHONPATH="${PROJECT_ROOT}:${PYTHONPATH}"

cd "${PROJECT_ROOT}"

echo "==========================================="
echo "Phase 3: 多实例 AI 异常检测 - 在线服务"
echo "==========================================="
echo ""

# 检查模型和基线文件
if [ ! -f "model/phase3_lstm_cpu.pt" ]; then
    echo "❌ 模型文件不存在: model/phase3_lstm_cpu.pt"
    echo ""
    echo "请先运行离线训练："
    echo "  bash scripts/run_phase3_offline.sh"
    echo ""
    exit 1
fi

if [ ! -f "baseline/phase3_bucket_mu_sigma.json" ]; then
    echo "❌ 基线文件不存在: baseline/phase3_bucket_mu_sigma.json"
    echo ""
    echo "请先运行离线训练："
    echo "  bash scripts/run_phase3_offline.sh"
    echo ""
    exit 1
fi

echo "✅ 模型文件: model/phase3_lstm_cpu.pt"
echo "✅ 基线文件: baseline/phase3_bucket_mu_sigma.json"
echo ""

# 读取实例列表
echo "监控实例:"
grep -A 10 "^instances:" config/scenarios/phase3.yaml | grep "id:" | awk '{print "  -", $2}' | tr -d '"'
echo ""

echo "启动 Prometheus Exporter..."
echo "访问 http://localhost:8080/metrics 查看指标"
echo "按 Ctrl+C 停止服务"
echo ""
echo "==========================================="
echo ""

python3 online/phase3_multi_instance/exporter.py
