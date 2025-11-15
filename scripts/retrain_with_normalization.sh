#!/bin/bash
# 重新训练模型并构建基线（使用数据归一化）

set -e  # 遇到错误立即退出

echo "=================================="
echo "🚀 重新训练 AI 异常检测模型"
echo "=================================="
echo ""

# 1. 备份旧模型和基线
if [ -f "model/phase1_lstm_cpu.pt" ]; then
    echo "📦 备份旧模型..."
    cp model/phase1_lstm_cpu.pt model/phase1_lstm_cpu.pt.bak_$(date +%Y%m%d_%H%M%S)
fi

if [ -f "baseline/phase1_bucket_mu_sigma.json" ]; then
    echo "📦 备份旧基线..."
    cp baseline/phase1_bucket_mu_sigma.json baseline/phase1_bucket_mu_sigma.json.bak_$(date +%Y%m%d_%H%M%S)
fi

echo ""
echo "=================================="
echo "📚 Step 1/2: 训练模型（含归一化）"
echo "=================================="
python3 -m offline.phase1_single_metric.train_lstm_cpu

if [ $? -ne 0 ]; then
    echo "❌ 训练失败！请检查日志。"
    exit 1
fi

echo ""
echo "=================================="
echo "📊 Step 2/2: 构建残差基线"
echo "=================================="
python3 -m offline.phase1_single_metric.build_baseline_bucket

if [ $? -ne 0 ]; then
    echo "❌ 基线构建失败！请检查日志。"
    exit 1
fi

echo ""
echo "=================================="
echo "✅ 重新训练完成！"
echo "=================================="
echo ""
echo "生成的文件："
echo "  - model/phase1_lstm_cpu.pt (新模型)"
echo "  - model/phase1_cpu_scaler.json (归一化参数)"
echo "  - baseline/phase1_bucket_mu_sigma.json (新基线)"
echo ""
echo "下一步：重启在线推理服务以加载新模型"
echo "  $ bash scripts/run_phase1_online.sh"
echo ""
