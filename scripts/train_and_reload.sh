#!/bin/bash
# 训练新模型并自动热加载

set -e

echo "============================================================"
echo "🔄 训练并热加载新模型"
echo "============================================================"
echo ""

# 检查服务是否运行
if ! curl -s http://localhost:8080/health >/dev/null 2>&1; then
    echo "⚠️  在线服务未运行"
    echo "请先启动服务："
    echo "  python3 -m online.phase1_single_metric.exporter &"
    exit 1
fi

echo "✅ 在线服务正在运行"
echo ""

# 1. 重新训练
echo "1️⃣  重新训练模型..."
echo "============================================================"
bash scripts/safe_retrain.sh

if [ $? -ne 0 ]; then
    echo "❌ 训练失败！"
    exit 1
fi

echo ""
echo "============================================================"
echo "2️⃣  触发热加载..."
echo "============================================================"

RESPONSE=$(curl -s -w "\nHTTP_CODE:%{http_code}" -X POST http://localhost:8080/reload)
HTTP_CODE=$(echo "$RESPONSE" | grep "HTTP_CODE" | cut -d: -f2)
BODY=$(echo "$RESPONSE" | sed '/HTTP_CODE/d')

if [ "$HTTP_CODE" = "200" ]; then
    echo "✅ 模型热加载成功！"
    echo ""
    echo "响应："
    echo "$BODY" | python3 -m json.tool 2>/dev/null || echo "$BODY"
else
    echo "❌ 热加载失败 (HTTP $HTTP_CODE)"
    echo ""
    echo "响应："
    echo "$BODY"
    echo ""
    echo "💡 建议："
    echo "  1. 查看服务日志：tail -f logs/exporter_*.log"
    echo "  2. 手动重启服务"
    exit 1
fi

echo ""
echo "============================================================"
echo "3️⃣  验证新配置..."
echo "============================================================"

INFO=$(curl -s http://localhost:8080/info)
echo "$INFO" | python3 -m json.tool 2>/dev/null || echo "$INFO"

echo ""
echo "============================================================"
echo "✅ 完成！"
echo "============================================================"
echo ""
echo "下一步："
echo "  • 监控预测效果：tail -f logs/exporter_*.log"
echo "  • 查看 Prometheus 指标：http://localhost:8080/metrics"
echo "  • 运行调试脚本：python3 -m offline.phase1_single_metric.debug_plot_cpu_pred"
echo ""
