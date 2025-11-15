#!/usr/bin/env bash

# 实时监控AI指标变化
# 按 Ctrl+C 退出

INTERVAL=2  # 刷新间隔（秒）
URL="http://localhost:8080/metrics"

echo "=========================================="
echo "AI异常检测指标实时监控"
echo "刷新间隔: ${INTERVAL}秒"
echo "按 Ctrl+C 退出"
echo "=========================================="
echo ""

while true; do
    # 清屏
    clear

    # 显示时间
    echo "最后更新: $(date '+%Y-%m-%d %H:%M:%S')"
    echo "=========================================="

    # 获取指标
    METRICS=$(curl -s "$URL" 2>/dev/null)

    if [ $? -eq 0 ]; then
        # 提取AI指标
        ACTUAL=$(echo "$METRICS" | grep "db_ai_cpu_actual{" | grep -o '[0-9.]\+$')
        PRED=$(echo "$METRICS" | grep "db_ai_cpu_pred{" | grep -o '[0-9.]\+$')
        SCORE=$(echo "$METRICS" | grep "db_ai_cpu_score{" | grep -o '[0-9.]\+$')
        ALERT=$(echo "$METRICS" | grep "db_ai_cpu_alert{" | grep -o '[0-9]\+$')
        RESIDUAL=$(echo "$METRICS" | grep "db_ai_cpu_residual{" | grep -o '[-0-9.]\+$')

        if [ -n "$ACTUAL" ]; then
            echo "📊 CPU指标:"
            echo "  实际值 (Actual):    $ACTUAL"
            echo "  预测值 (Predicted): $PRED"
            echo "  残差 (Residual):    $RESIDUAL"
            echo ""
            echo "🔍 异常检测:"
            echo "  异常评分 (Score):   $SCORE"

            if [ "$ALERT" == "1" ]; then
                echo "  告警状态:           🚨 ALERTING"
            else
                echo "  告警状态:           ✅ NORMAL"
            fi

            echo ""
            echo "----------------------------------------"

            # 可视化评分（简单的进度条）
            if [ -n "$SCORE" ]; then
                SCORE_INT=$(printf "%.0f" "$SCORE")
                echo -n "  Score进度: ["
                for i in $(seq 1 10); do
                    if [ $i -le $SCORE_INT ]; then
                        echo -n "█"
                    else
                        echo -n "░"
                    fi
                done
                echo "] ${SCORE}/10"
            fi

        else
            echo "⚠️  无数据（可能在初始化中...）"
        fi
    else
        echo "❌ 无法连接到 $URL"
        echo "   请确保在线服务正在运行："
        echo "   bash scripts/run_phase1_online.sh"
    fi

    echo ""
    echo "=========================================="
    echo "下次刷新: ${INTERVAL}秒后..."

    # 等待
    sleep $INTERVAL
done
