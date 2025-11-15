"""
Phase1: 调试可视化脚本

职责：
- 加载模型和基线
- 对指定时间范围内的数据进行预测
- 绘制对比图：
  1. 实际CPU vs 预测CPU
  2. 残差曲线
  3. 异常评分曲线
  4. 告警时段标记
"""

import os
import yaml
import torch
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from datetime import datetime, timedelta, timezone
import argparse
import logging

from offline.core.data_loader import PrometheusClient, load_cpu_history
from offline.core.features import add_time_features, build_sequences_single_metric
from offline.core.model_lstm import LSTMPredictor
from online.core.bucket_loader import load_bucket_stats, get_bucket_key
from online.core.scoring import compute_score_for_bucket

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


def load_config():
    with open("config/settings.yaml", "r") as f:
        settings = yaml.safe_load(f)
    with open("config/scenarios/phase1.yaml", "r") as f:
        scenario = yaml.safe_load(f)
    return settings, scenario


def main():
    parser = argparse.ArgumentParser(description="Debug visualization for Phase1 CPU prediction")
    parser.add_argument("--days", type=int, default=None, help="Number of days to visualize")
    parser.add_argument("--hours", type=int, default=None, help="Number of hours to visualize")
    parser.add_argument("--output", type=str, default="logs/debug_plot.png", help="Output plot file path")
    args = parser.parse_args()

    logger.info("=== Phase1 Debug Visualization Started ===")

    # 1. 加载配置
    settings, scenario = load_config()

    # 2. 计算时间范围（使用UTC时间）
    end_time = datetime.now(timezone.utc)

    # 优先使用 hours，其次使用 days，默认7天
    if args.hours is not None:
        start_time = end_time - timedelta(hours=args.hours)
        time_desc = f"{args.hours} hours"
    elif args.days is not None:
        start_time = end_time - timedelta(days=args.days)
        time_desc = f"{args.days} days"
    else:
        # 默认7天
        start_time = end_time - timedelta(days=7)
        time_desc = "7 days (default)"

    start = start_time.isoformat()
    end = end_time.isoformat()

    logger.info(f"Visualization range: {time_desc} (UTC: {start} to {end})")

    # 3. 加载数据
    prom = PrometheusClient(base_url=settings["prometheus"]["url"])
    inst_id = scenario["instance"]["id"]
    metric = scenario["metric"]["name"]

    logger.info(f"Loading data for instance: {inst_id}")

    df = load_cpu_history(
        prom=prom,
        instanceid=inst_id,
        metric=metric,
        start=start,
        end=end,
        step=scenario["metric"]["step"],
    )

    logger.info(f"Loaded {len(df)} data points")

    if df.empty or len(df) < 60:
        logger.error("Insufficient data for visualization")
        return

    # 4. 特征工程
    df = add_time_features(df, ts_col="timestamp")

    # 5. 构造序列
    X, y, ts_list = build_sequences_single_metric(df, value_col="cpu", seq_len=60)
    logger.info(f"Built {len(X)} sequences")

    # 6. 加载模型
    model = LSTMPredictor(input_dim=X.shape[-1])
    model_path = settings["model"]["phase1_path"]

    if not os.path.exists(model_path):
        logger.error(f"Model not found at {model_path}")
        return

    logger.info(f"Loading model from {model_path}")
    model.load_state_dict(torch.load(model_path, map_location="cpu"))
    model.eval()

    # 7. 预测
    with torch.no_grad():
        preds = model(torch.tensor(X, dtype=torch.float32)).numpy().flatten()

    actual = y
    residuals = actual - preds

    # 8. 加载基线并计算score
    bucket_stats = load_bucket_stats(settings["baseline"]["phase1_path"])
    scores = []
    alerts = []

    score_threshold = settings["alert"]["score_threshold"]
    cpu_threshold = settings["alert"]["cpu_threshold"]

    for res, ts, cpu in zip(residuals, ts_list, actual):
        hour = ts.hour
        dow = ts.dayofweek
        bucket_key = get_bucket_key(hour, dow)

        score = compute_score_for_bucket(
            residual=res,
            bucket_key=bucket_key,
            bucket_stats=bucket_stats
        )

        alert = (score > score_threshold) and (cpu > cpu_threshold)

        scores.append(score)
        alerts.append(alert)

    logger.info(f"Computed scores for {len(scores)} data points")

    # 9. 绘图
    fig, axes = plt.subplots(4, 1, figsize=(16, 12), sharex=True)

    # 9.1 实际 vs 预测 CPU
    axes[0].plot(ts_list, actual, label="Actual CPU", color="blue", linewidth=1.5)
    axes[0].plot(ts_list, preds, label="Predicted CPU", color="green", linewidth=1.5, linestyle="--")
    axes[0].axhline(y=cpu_threshold, color='red', linestyle=':', label=f'CPU Threshold ({cpu_threshold})')
    axes[0].set_ylabel("CPU Usage")
    axes[0].set_title(f"Phase1 CPU Prediction Debug - Instance: {inst_id}")
    axes[0].legend(loc="upper right")
    axes[0].grid(True, alpha=0.3)

    # 9.2 残差
    axes[1].plot(ts_list, residuals, label="Residual (Actual - Pred)", color="purple", linewidth=1)
    axes[1].axhline(y=0, color='black', linestyle='-', linewidth=0.8)
    axes[1].set_ylabel("Residual")
    axes[1].legend(loc="upper right")
    axes[1].grid(True, alpha=0.3)

    # 9.3 异常评分
    axes[2].plot(ts_list, scores, label="Anomaly Score", color="orange", linewidth=1)
    axes[2].axhline(y=score_threshold, color='red', linestyle='--', label=f'Score Threshold ({score_threshold})')
    axes[2].set_ylabel("Score")
    axes[2].legend(loc="upper right")
    axes[2].grid(True, alpha=0.3)

    # 9.4 告警状态
    alert_values = [1 if a else 0 for a in alerts]
    axes[3].fill_between(ts_list, 0, alert_values, color='red', alpha=0.3, label="Alert")
    axes[3].set_ylabel("Alert")
    axes[3].set_xlabel("Time")
    axes[3].set_ylim(-0.1, 1.1)
    axes[3].set_yticks([0, 1])
    axes[3].set_yticklabels(["Normal", "Alert"])
    axes[3].legend(loc="upper right")
    axes[3].grid(True, alpha=0.3)

    plt.tight_layout()

    # 10. 保存图像
    os.makedirs(os.path.dirname(args.output), exist_ok=True)
    plt.savefig(args.output, dpi=150, bbox_inches='tight')
    logger.info(f"Plot saved to {args.output}")

    # 11. 统计信息
    alert_count = sum(alerts)
    alert_rate = alert_count / len(alerts) * 100 if len(alerts) > 0 else 0

    logger.info("=== Statistics ===")
    logger.info(f"Total data points: {len(actual)}")
    logger.info(f"Alert count: {alert_count} ({alert_rate:.2f}%)")
    logger.info(f"Max score: {max(scores):.2f}")
    logger.info(f"Mean residual: {np.mean(residuals):.4f}")
    logger.info(f"Std residual: {np.std(residuals):.4f}")

    plt.show()


if __name__ == "__main__":
    main()
