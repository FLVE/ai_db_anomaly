"""
Phase3: 多实例残差基线构建

职责：
- 加载训练好的多实例共享模型
- 对每个实例使用健康历史数据计算残差
- 支持两种基线策略：
  1. per_instance: 每个实例独立统计 μ、σ（推荐）
  2. global: 所有实例混合统计 μ、σ
- 输出 baseline/phase3_bucket_mu_sigma.json
"""

import os
import json
import yaml
import numpy as np
import torch
from datetime import datetime, timedelta, timezone
import logging
import pandas as pd

from offline.core.data_loader import PrometheusClient, load_cpu_history
from offline.core.features import add_time_features, build_sequences_single_metric
from offline.core.model_lstm import LSTMPredictor

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


def load_config():
    with open("config/settings.yaml", "r") as f:
        settings = yaml.safe_load(f)
    with open("config/scenarios/phase3.yaml", "r") as f:
        scenario = yaml.safe_load(f)
    return settings, scenario


def main():
    logger.info("=== Phase3 Multi-Instance Baseline Construction Started ===")

    # 1. 加载配置
    settings, scenario = load_config()

    # 2. 获取实例列表和基线策略
    instances = scenario['instances']
    if not instances:
        logger.error("配置中未找到实例列表！")
        return

    instance_ids = [inst['id'] for inst in instances]
    strategy = scenario['baseline'].get('strategy', 'per_instance')
    logger.info(f"基线策略: {strategy}")
    logger.info(f"将为 {len(instance_ids)} 个实例构建基线: {instance_ids}")

    # 3. 计算基线数据时间范围
    baseline_days = scenario['baseline']['days']
    end_time = datetime.now(timezone.utc)
    start_time = end_time - timedelta(days=baseline_days)

    start = start_time.isoformat()
    end = end_time.isoformat()

    logger.info(f"基线数据范围: {baseline_days} 天 (UTC: {start} to {end})")

    # 4. 加载模型
    model = LSTMPredictor(input_dim=5)  # CPU单指标：5维特征
    model_path = settings["model"].get("phase3_path", "model/phase3_lstm_cpu.pt")

    if not os.path.exists(model_path):
        logger.error(f"模型文件不存在: {model_path}")
        logger.error("请先运行训练脚本: python3 offline/phase3_multi_instance/train_lstm_multi_instance.py")
        return

    logger.info(f"加载模型: {model_path}")
    model.load_state_dict(torch.load(model_path, map_location="cpu"))
    model.eval()

    # 5. 对每个实例计算残差
    prom = PrometheusClient(base_url=settings["prometheus"]["url"])
    metric_name = scenario['metric']['name']
    step = scenario['metric']['step']

    all_residuals = []  # 用于存储所有实例的残差数据

    for inst_id in instance_ids:
        logger.info(f"处理实例 {inst_id}...")

        try:
            # 加载健康数据
            df = load_cpu_history(
                prom=prom,
                instanceid=inst_id,
                metric=metric_name,
                start=start,
                end=end,
                step=step,
            )

            if df.empty or len(df) < 100:
                logger.warning(f"实例 {inst_id}: 数据不足，跳过")
                continue

            logger.info(f"实例 {inst_id}: 加载 {len(df)} 条数据")

            # 特征工程
            df = add_time_features(df, ts_col="timestamp")

            # 构造序列
            X, y, ts_list = build_sequences_single_metric(df, value_col="cpu", seq_len=60)

            if len(X) == 0:
                logger.warning(f"实例 {inst_id}: 未生成有效序列，跳过")
                continue

            logger.info(f"实例 {inst_id}: 生成 {len(X)} 个序列")

            # 预测
            with torch.no_grad():
                preds = model(torch.tensor(X, dtype=torch.float32)).numpy().flatten()

            residuals = y - preds

            # 存储残差信息
            for res, ts in zip(residuals, ts_list):
                all_residuals.append({
                    'instanceid': inst_id,
                    'residual': res,
                    'hour': ts.hour,
                    'dow': ts.dayofweek,
                    'timestamp': ts
                })

            logger.info(f"实例 {inst_id}: 计算 {len(residuals)} 个残差")

        except Exception as e:
            logger.error(f"实例 {inst_id}: 处理失败 - {e}")
            continue

    if not all_residuals:
        logger.error("所有实例均未生成有效残差！无法构建基线")
        return

    logger.info(f"总共收集 {len(all_residuals)} 个残差数据点")

    # 6. 根据策略构建bucket统计
    bucket_stats = {}
    MIN_SAMPLES = 50

    if strategy == "per_instance":
        logger.info("使用 per_instance 策略：每个实例独立统计")

        # 按 (instanceid, hour, dow) 分桶
        bucket_values = {}
        instance_hour_values = {}  # 实例+hour级别fallback
        instance_global_values = {}  # 实例级别fallback

        for item in all_residuals:
            inst_id = item['instanceid']
            hour = item['hour']
            dow = item['dow']
            res = item['residual']

            # 主桶: instanceid|hour-dow
            key = f"{inst_id}|{hour}-{dow}"
            bucket_values.setdefault(key, []).append(res)

            # 实例+hour fallback
            hour_key = f"{inst_id}|hour-{hour}"
            instance_hour_values.setdefault(hour_key, []).append(res)

            # 实例级别 fallback
            instance_global_values.setdefault(inst_id, []).append(res)

        # 构建主桶
        for key, values in bucket_values.items():
            arr = np.array(values)
            count = len(arr)

            if count >= MIN_SAMPLES:
                mu = float(arr.mean())
                sigma = float(arr.std())
                if sigma < 1e-4:
                    sigma = 0.05
                bucket_stats[key] = {"mu": mu, "sigma": sigma, "count": count}

        logger.info(f"创建 {len(bucket_stats)} 个 (instance|hour-dow) 桶")

        # 构建实例+hour fallback桶
        for key, values in instance_hour_values.items():
            arr = np.array(values)
            count = len(arr)

            if count >= MIN_SAMPLES:
                mu = float(arr.mean())
                sigma = float(arr.std())
                if sigma < 1e-4:
                    sigma = 0.05
                bucket_stats[key] = {"mu": mu, "sigma": sigma, "count": count}

        logger.info(f"创建 {len([k for k in bucket_stats if 'hour-' in k])} 个 (instance|hour) fallback桶")

        # 构建实例级别 global fallback
        for inst_id, values in instance_global_values.items():
            arr = np.array(values)
            if len(arr) > 0:
                mu = float(arr.mean())
                sigma = float(arr.std())
                if sigma < 1e-4:
                    sigma = 0.05
                bucket_stats[f"{inst_id}|global"] = {"mu": mu, "sigma": sigma, "count": len(arr)}

        logger.info(f"创建 {len(instance_ids)} 个实例级别 global fallback桶")

    else:  # global 策略
        logger.info("使用 global 策略：所有实例混合统计")

        # 按 (hour, dow) 分桶（不区分实例）
        bucket_values = {}
        hour_values = {}
        all_res = []

        for item in all_residuals:
            hour = item['hour']
            dow = item['dow']
            res = item['residual']

            # 主桶: hour-dow
            key = f"{hour}-{dow}"
            bucket_values.setdefault(key, []).append(res)

            # hour fallback
            hour_values.setdefault(hour, []).append(res)

            # global fallback
            all_res.append(res)

        # 构建主桶
        for key, values in bucket_values.items():
            arr = np.array(values)
            count = len(arr)

            if count >= MIN_SAMPLES:
                mu = float(arr.mean())
                sigma = float(arr.std())
                if sigma < 1e-4:
                    sigma = 0.05
                bucket_stats[key] = {"mu": mu, "sigma": sigma, "count": count}

        logger.info(f"创建 {len(bucket_stats)} 个 (hour-dow) 桶")

        # 构建 hour fallback
        for hour, values in hour_values.items():
            arr = np.array(values)
            count = len(arr)

            if count >= MIN_SAMPLES:
                mu = float(arr.mean())
                sigma = float(arr.std())
                if sigma < 1e-4:
                    sigma = 0.05
                bucket_stats[f"hour-{hour}"] = {"mu": mu, "sigma": sigma, "count": count}

        logger.info(f"创建 {len([k for k in bucket_stats if k.startswith('hour-')])} 个 hour fallback桶")

        # 构建 global fallback
        if all_res:
            arr = np.array(all_res)
            mu = float(arr.mean())
            sigma = float(arr.std())
            if sigma < 1e-4:
                sigma = 0.05
            bucket_stats["global"] = {"mu": mu, "sigma": sigma, "count": len(arr)}

        logger.info("创建 global fallback桶")

    # 7. 保存基线
    os.makedirs("baseline", exist_ok=True)
    baseline_path = settings["baseline"].get("phase3_path", "baseline/phase3_bucket_mu_sigma.json")

    with open(baseline_path, "w") as f:
        json.dump(bucket_stats, f, indent=2, ensure_ascii=False)

    logger.info(f"=== 基线构建完成！保存至 {baseline_path} ===")
    logger.info(f"总桶数: {len(bucket_stats)}")
    logger.info(f"基线策略: {strategy}")


if __name__ == "__main__":
    main()
