"""
Phase1: 基于训练好模型构建残差时间桶基线

职责：
- 加载模型
- 使用一段健康历史数据
- 计算每个时间点 residual = actual - pred
- 按 (hour, dow) 分桶统计 μ、σ
- 构建三级fallback桶：(hour,dow) -> hour -> global
- 输出 baseline/phase1_bucket_mu_sigma.json
"""

import os
import json
from offline.core.config_loader import load_yaml_with_env
import numpy as np
import torch
from datetime import datetime, timedelta, timezone
import logging

from offline.core.data_loader import PrometheusClient, load_cpu_history
from offline.core.features import add_time_features, build_sequences_single_metric
from offline.core.model_lstm import LSTMPredictor
from offline.core.scaler import CPUScaler

# 配置日志：同时输出到文件和控制台
os.makedirs("logs", exist_ok=True)
log_file = f"logs/baseline_{datetime.now().strftime('%Y%m%d')}.log"

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(log_file, encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)
logger.info(f"Log file: {log_file}")


def load_config():
    """加载配置文件（支持环境变量替换）"""
    settings = load_yaml_with_env("config/settings.yaml")
    scenario = load_yaml_with_env("config/scenarios/phase1.yaml")
    return settings, scenario


def main():
    logger.info("=== Phase1 Baseline Construction Started ===")
    settings, scenario = load_config()

    # 1. 计算健康数据时间范围（默认最近14天，使用UTC时间）
    baseline_days = scenario.get("baseline", {}).get("days", 14)
    end_time = datetime.now(timezone.utc)
    start_time = end_time - timedelta(days=baseline_days)

    start = start_time.isoformat()
    end = end_time.isoformat()

    logger.info(f"Baseline data range: {baseline_days} days (UTC: {start} to {end})")

    # 2. 加载数据
    prom = PrometheusClient(base_url=settings["prometheus"]["url"])
    inst_id = scenario["instance"]["id"]
    metric = scenario["metric"]["name"]

    logger.info(f"Loading health data for instance: {inst_id}, metric: {metric}")

    df = load_cpu_history(
        prom=prom,
        instanceid=inst_id,
        metric=metric,
        start=start,
        end=end,
        step=scenario["metric"]["step"],
    )

    logger.info(f"Loaded {len(df)} data points")

    if df.empty:
        logger.error("No data loaded! Cannot build baseline.")
        return

    # 3. 特征工程
    time_features = scenario.get("features", {}).get("time_features", ["hour", "dow"])
    logger.info(f"Using time features: {time_features}")
    df = add_time_features(df, ts_col="timestamp", features=time_features)

    # 3.5 加载 scaler 并归一化 CPU 数据
    scaler_path = "model/phase1_cpu_scaler.json"
    if not os.path.exists(scaler_path):
        logger.error(f"Scaler not found at {scaler_path}. Please train the model first!")
        return

    logger.info(f"Loading scaler from {scaler_path}")
    scaler = CPUScaler.load(scaler_path)
    df['cpu_normalized'] = scaler.transform(df['cpu'].values)

    # 4. 构造序列（使用归一化后的 CPU）
    seq_len = scenario.get("sequence", {}).get("window_length", 60)
    logger.info(f"Using sequence window length: {seq_len} minutes")

    X, y, ts_list = build_sequences_single_metric(
        df,
        value_col="cpu_normalized",
        seq_len=seq_len,
        time_features=time_features
    )
    logger.info(f"Built {len(X)} sequences for baseline calculation")

    if len(X) == 0:
        logger.error("No sequences generated! Cannot build baseline.")
        return

    # 5. 加载模型并预测
    model = LSTMPredictor(input_dim=X.shape[-1])
    model_path = settings["model"]["phase1_path"]

    if not os.path.exists(model_path):
        logger.error(f"Model not found at {model_path}. Please train the model first!")
        return

    logger.info(f"Loading model from {model_path}")
    model.load_state_dict(torch.load(model_path, map_location="cpu"))
    model.eval()

    # 分批预测以降低内存使用
    batch_size = 512  # 每批512个样本
    preds = []

    logger.info(f"Predicting in batches of {batch_size} samples...")
    with torch.no_grad():
        for i in range(0, len(X), batch_size):
            batch_X = X[i:i+batch_size]
            batch_tensor = torch.tensor(batch_X, dtype=torch.float32)
            batch_preds = model(batch_tensor).numpy().flatten()
            preds.extend(batch_preds)

            if (i // batch_size) % 10 == 0:
                logger.info(f"  Processed {i}/{len(X)} samples ({100*i/len(X):.1f}%)")

    preds = np.array(preds)
    residuals = y - preds
    logger.info(f"Computed {len(residuals)} residuals")

    # 6. 按 (hour, dow) 分桶
    bucket_values = {}
    hour_values = {}  # hour-only桶
    all_residuals = []  # global桶

    for res, ts in zip(residuals, ts_list):
        hour = ts.hour
        dow = ts.dayofweek
        key = f"{hour}-{dow}"

        bucket_values.setdefault(key, []).append(res)
        hour_values.setdefault(hour, []).append(res)
        all_residuals.append(res)

    logger.info(f"Created {len(bucket_values)} (hour, dow) buckets")

    # 7. 构建bucket_stats（含三级fallback）
    bucket_stats = {}
    MIN_SAMPLES = 50  # 最小样本数阈值

    # 7.1 处理 (hour, dow) 桶
    sufficient_buckets = 0
    insufficient_buckets = 0

    for key, values in bucket_values.items():
        arr = np.array(values)
        count = len(arr)

        if count >= MIN_SAMPLES:
            # 样本充足，使用此桶
            mu = float(arr.mean())
            sigma = float(arr.std())
            if sigma < 1e-4:
                sigma = 0.05
            bucket_stats[key] = {"mu": mu, "sigma": sigma, "count": count}
            sufficient_buckets += 1
        else:
            insufficient_buckets += 1

    logger.info(f"Sufficient (hour, dow) buckets: {sufficient_buckets}")
    logger.info(f"Insufficient (hour, dow) buckets: {insufficient_buckets} (will fallback to hour-only)")

    # 7.2 构建hour-only桶（作为fallback）
    hour_buckets_created = 0
    for hour, values in hour_values.items():
        arr = np.array(values)
        count = len(arr)

        if count >= MIN_SAMPLES:
            mu = float(arr.mean())
            sigma = float(arr.std())
            if sigma < 1e-4:
                sigma = 0.05
            hour_key = f"hour-{hour}"
            bucket_stats[hour_key] = {"mu": mu, "sigma": sigma, "count": count}
            hour_buckets_created += 1

    logger.info(f"Hour-only fallback buckets created: {hour_buckets_created}")

    # 7.3 构建global桶（最终fallback）
    if len(all_residuals) > 0:
        arr = np.array(all_residuals)
        mu = float(arr.mean())
        sigma = float(arr.std())
        if sigma < 1e-4:
            sigma = 0.05
        bucket_stats["global"] = {"mu": mu, "sigma": sigma, "count": len(arr)}
        logger.info(f"Global fallback bucket created with {len(arr)} samples")

    # 8. 保存基线
    os.makedirs("baseline", exist_ok=True)
    baseline_path = settings["baseline"]["phase1_path"]

    with open(baseline_path, "w") as f:
        json.dump(bucket_stats, f, indent=2, ensure_ascii=False)

    logger.info(f"=== Baseline construction completed! Saved to {baseline_path} ===")
    logger.info(f"Total buckets in baseline: {len(bucket_stats)}")


if __name__ == "__main__":
    main()
