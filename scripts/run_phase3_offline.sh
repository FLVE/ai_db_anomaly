#!/usr/bin/env bash
#
# Phase 3 离线流程：多实例训练与基线构建
#
# 用法:
#   bash scripts/run_phase3_offline.sh
#

set -e

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PYTHONPATH="${PROJECT_ROOT}:${PYTHONPATH}"

cd "${PROJECT_ROOT}"

echo "==========================================="
echo "Phase 3: 多实例 CPU 异常检测 - 离线流程"
echo "==========================================="
echo ""

# 1. 训练模型
echo "[1/2] 训练多实例共享LSTM模型..."
echo "-------------------------------------------"
python3 offline/phase3_multi_instance/train_lstm_multi_instance.py

if [ $? -ne 0 ]; then
    echo ""
    echo "❌ 训练失败！"
    exit 1
fi

echo ""
echo "✅ 模型训练完成"
echo ""

# 2. 构建基线
echo "[2/2] 构建多实例残差基线..."
echo "-------------------------------------------"
python3 offline/phase3_multi_instance/build_baseline_multi_instance.py

if [ $? -ne 0 ]; then
    echo ""
    echo "❌ 基线构建失败！"
    exit 1
fi

echo ""
echo "✅ 基线构建完成"
echo ""

echo "==========================================="
echo "Phase 3 离线流程执行完毕！"
echo "==========================================="
echo ""
echo "生成文件:"
echo "  - model/phase3_lstm_cpu.pt"
echo "  - baseline/phase3_bucket_mu_sigma.json"
echo ""
echo "下一步："
echo "  运行在线服务："
echo "  bash scripts/run_phase3_online.sh"
echo ""
