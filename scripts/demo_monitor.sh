#!/usr/bin/env bash
# 快速演示监控工具

echo "========================================"
echo "AI异常检测系统 - 实时监控演示"
echo "========================================"
echo ""
echo "选择监控工具："
echo "  1) 简单版本 (Bash + watch)"
echo "  2) 高级版本 (Python + 趋势图)"
echo ""
read -p "请选择 (1/2): " choice

case $choice in
    1)
        echo "启动简单监控工具..."
        bash scripts/watch_metrics.sh
        ;;
    2)
        echo "启动高级监控工具..."
        python3 scripts/watch_metrics_live.py
        ;;
    *)
        echo "无效选择"
        exit 1
        ;;
esac
