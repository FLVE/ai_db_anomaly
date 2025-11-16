#!/bin/bash
# 安全的重新训练脚本（内存优化版）

set -e

echo "============================================================"
echo "🚀 安全重新训练（内存优化）"
echo "============================================================"
echo ""

# 显示当前配置
echo "📋 当前配置："
python3 << 'EOF'
import yaml
with open("config/scenarios/phase1.yaml", "r") as f:
    cfg = yaml.safe_load(f)
print(f"  窗口长度: {cfg['sequence']['window_length']} 分钟")
print(f"  时间特征: {cfg['features']['time_features']}")
print(f"  训练天数: {cfg['train']['days']} 天")
print(f"  训练轮数: {cfg['train']['epochs']}")
print(f"  特征维度: 1 + {len(cfg['features']['time_features'])} × 2 = {1 + len(cfg['features']['time_features']) * 2}")
EOF

echo ""
read -p "确认配置正确？继续训练 (y/n): " -n 1 -r
echo
if [[ ! $REPLY =~ ^[Yy]$ ]]; then
    echo "❌ 已取消"
    exit 1
fi

# 1. 备份旧模型
if [ -f "model/phase1_lstm_cpu.pt" ]; then
    BACKUP_TIME=$(date +%Y%m%d_%H%M%S)
    echo "📦 备份旧模型..."
    cp model/phase1_lstm_cpu.pt "model/phase1_lstm_cpu.pt.bak_${BACKUP_TIME}"
    echo "   已备份到: model/phase1_lstm_cpu.pt.bak_${BACKUP_TIME}"
fi

if [ -f "baseline/phase1_bucket_mu_sigma.json" ]; then
    echo "📦 备份旧基线..."
    cp baseline/phase1_bucket_mu_sigma.json "baseline/phase1_bucket_mu_sigma.json.bak_${BACKUP_TIME}"
    echo "   已备份到: baseline/phase1_bucket_mu_sigma.json.bak_${BACKUP_TIME}"
fi

echo ""
echo "============================================================"
echo "📚 Step 1/2: 训练模型"
echo "============================================================"

# 清理可能的垃圾回收
python3 -c "import gc; gc.collect()" 2>/dev/null || true

# 训练
python3 -m offline.phase1_single_metric.train_lstm_cpu

if [ $? -ne 0 ]; then
    echo "❌ 训练失败！"
    exit 1
fi

echo ""
echo "✅ 训练完成"
echo ""

# 强制垃圾回收
python3 -c "import gc; gc.collect()" 2>/dev/null || true
sleep 2

echo "============================================================"
echo "📊 Step 2/2: 构建基线"
echo "============================================================"

# 构建基线
python3 -m offline.phase1_single_metric.build_baseline_bucket

if [ $? -ne 0 ]; then
    echo "❌ 基线构建失败！"
    echo "💡 提示：可能是内存不足，请尝试："
    echo "   1. 减少 baseline.days（当前7天）"
    echo "   2. 重启终端清理内存后重试"
    exit 1
fi

echo ""
echo "============================================================"
echo "✅ 重新训练完成！"
echo "============================================================"
echo ""
echo "生成的文件："
echo "  ✓ model/phase1_lstm_cpu.pt"
echo "  ✓ model/phase1_cpu_scaler.json"
echo "  ✓ baseline/phase1_bucket_mu_sigma.json"
echo ""
echo "日志文件："
ls -1t logs/train_*.log | head -1
ls -1t logs/baseline_*.log | head -1
echo ""
echo "下一步："
echo "  1. 查看训练日志确认收敛"
echo "  2. 运行调试脚本验证效果："
echo "     python3 -m offline.phase1_single_metric.debug_plot_cpu_pred"
echo "  3. 重启在线服务加载新模型"
echo ""
