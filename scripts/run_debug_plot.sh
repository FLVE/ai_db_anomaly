#!/usr/bin/env bash
set -e

# 获取脚本所在目录的父目录（项目根目录）
PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# 设置PYTHONPATH为项目根目录
export PYTHONPATH="${PROJECT_ROOT}:${PYTHONPATH}"

# 切换到项目根目录
cd "${PROJECT_ROOT}"

# 默认参数
DAYS=""
HOURS=""
OUTPUT="logs/debug_plot.png"

# 解析命令行参数
while [[ $# -gt 0 ]]; do
    case $1 in
        --days)
            DAYS="$2"
            shift 2
            ;;
        --hours)
            HOURS="$2"
            shift 2
            ;;
        --output)
            OUTPUT="$2"
            shift 2
            ;;
        *)
            echo "Unknown option: $1"
            echo "Usage: $0 [--days DAYS] [--hours HOURS] [--output OUTPUT]"
            echo ""
            echo "Examples:"
            echo "  $0 --hours 2                    # 查看最近2小时"
            echo "  $0 --days 7                     # 查看最近7天"
            echo "  $0 --hours 6 --output plot.png  # 查看最近6小时，输出到plot.png"
            exit 1
            ;;
    esac
done

echo "[Debug Plot] Project root: ${PROJECT_ROOT}"

# 构造Python命令参数
PYTHON_ARGS=""

if [[ -n "$HOURS" ]]; then
    echo "[Debug Plot] Time range: ${HOURS} hours"
    PYTHON_ARGS="--hours ${HOURS}"
elif [[ -n "$DAYS" ]]; then
    echo "[Debug Plot] Time range: ${DAYS} days"
    PYTHON_ARGS="--days ${DAYS}"
else
    echo "[Debug Plot] Time range: 7 days (default)"
fi

echo "[Debug Plot] Output: ${OUTPUT}"

python3 offline/phase1_single_metric/debug_plot_cpu_pred.py ${PYTHON_ARGS} --output ${OUTPUT}
