"""
Phase1: 单实例单指标 LSTM 训练脚本

职责：
- 加载配置
- 从 Prometheus 拉取指定实例 CPU 数据
- 特征工程 + 构造 60 分钟序列
- 训练 LSTM 模型
- 保存 model/phase1_lstm_cpu.pt
"""

import os
import torch
import torch.nn as nn
from torch.utils.data import TensorDataset, DataLoader
from datetime import datetime, timedelta, timezone
import pandas as pd
import logging

from offline.core.data_loader import PrometheusClient, load_cpu_history
from offline.core.features import add_time_features, build_sequences_single_metric
from offline.core.model_lstm import LSTMPredictor
from offline.core.scaler import CPUScaler
from offline.core.config_loader import load_yaml_with_env

# 配置日志：同时输出到文件和控制台
os.makedirs("logs", exist_ok=True)
log_file = f"logs/train_{datetime.now().strftime('%Y%m%d')}.log"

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


def clean_fault_periods(df: pd.DataFrame, fault_periods: list) -> pd.DataFrame:
    """
    剔除故障时段的数据

    Args:
        df: 原始数据
        fault_periods: 故障时段列表，格式为 [{"start": "ISO时间", "end": "ISO时间"}, ...]

    Returns:
        清洗后的数据
    """
    if not fault_periods:
        return df

    df_clean = df.copy()
    for period in fault_periods:
        start = pd.to_datetime(period["start"])
        end = pd.to_datetime(period["end"])
        before_len = len(df_clean)
        df_clean = df_clean[~((df_clean["timestamp"] >= start) & (df_clean["timestamp"] <= end))]
        removed = before_len - len(df_clean)
        if removed > 0:
            logger.info(f"Removed {removed} points in fault period [{start} to {end}]")

    return df_clean


def detect_and_remove_anomalies(df: pd.DataFrame, cpu_threshold: float = 0.9, duration_minutes: int = 15) -> pd.DataFrame:
    """
    自动检测并移除明显异常时段（CPU > threshold 且持续 >= duration_minutes）

    Args:
        df: 数据DataFrame
        cpu_threshold: CPU阈值
        duration_minutes: 持续时间（分钟）

    Returns:
        清洗后的数据
    """
    if df.empty:
        return df

    df_clean = df.copy().reset_index(drop=True)

    # 标记高CPU时段
    high_cpu_mask = df_clean["cpu"] > cpu_threshold

    # 查找连续高CPU的时段
    groups = []
    start_idx = None

    for i in range(len(df_clean)):
        if high_cpu_mask.iloc[i]:
            if start_idx is None:
                start_idx = i
        else:
            if start_idx is not None:
                groups.append((start_idx, i - 1))
                start_idx = None

    # 处理最后一个group
    if start_idx is not None:
        groups.append((start_idx, len(df_clean) - 1))

    # 移除持续时间 >= duration_minutes 的时段
    indices_to_remove = []
    for start_idx, end_idx in groups:
        duration = end_idx - start_idx + 1  # 数据点数量（分钟数）
        if duration >= duration_minutes:
            indices_to_remove.extend(range(start_idx, end_idx + 1))
            logger.info(f"Detected anomaly: CPU>{cpu_threshold} for {duration} minutes at index {start_idx}-{end_idx}")

    if indices_to_remove:
        df_clean = df_clean.drop(indices_to_remove).reset_index(drop=True)
        logger.info(f"Removed {len(indices_to_remove)} anomalous data points")

    return df_clean


def main():
    logger.info("=== Phase1 LSTM Training Started ===")
    settings, scenario = load_config()

    # 1. 计算训练时间范围（使用UTC时间）
    train_days = scenario["train"]["days"]
    end_time = datetime.now(timezone.utc)
    start_time = end_time - timedelta(days=train_days)

    start = start_time.isoformat()
    end = end_time.isoformat()

    logger.info(f"Training data range: {train_days} days (UTC: {start} to {end})")

    # 2. 加载数据
    prom = PrometheusClient(base_url=settings["prometheus"]["url"])
    inst_id = scenario["instance"]["id"]
    metric = scenario["metric"]["name"]

    logger.info(f"Loading data for instance: {inst_id}, metric: {metric}")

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
        logger.error("No data loaded! Check Prometheus connection and query parameters.")
        return

    # 3. 数据清洗
    # 3.1 过滤负值（Prometheus 数据中可能存在异常负值）
    logger.info("Filtering negative CPU values...")
    before_len = len(df)
    df = df[df['cpu'] >= 0].reset_index(drop=True)
    removed_negative = before_len - len(df)
    if removed_negative > 0:
        logger.info(f"Removed {removed_negative} negative CPU values ({removed_negative/before_len*100:.2f}%)")

    # 3.2 剔除明确的故障时段（通过配置文件指定）
    fault_periods = scenario["train"].get("exclude_fault_periods", [])
    if fault_periods:
        logger.info(f"Cleaning {len(fault_periods)} fault periods...")
        df = clean_fault_periods(df, fault_periods)

    # 3.3 不自动剔除高峰数据
    # 重要：如果您的业务有每小时、每天的固定高峰（如每小时初 CPU 80-90%），
    # 这些高峰应该保留在训练数据中，让模型学习周期性模式。
    # 只有明确的故障时段才应该通过 exclude_fault_periods 配置删除。
    #
    # 如果确实需要自动剔除异常，请确保阈值使用百分比格式（如 90 而不是 0.9）：
    # auto_remove_anomalies = scenario["train"].get("auto_remove_anomalies", False)
    # if auto_remove_anomalies:
    #     logger.info("Auto-detecting and removing anomalies (CPU>90 for 15+ min)...")
    #     df = detect_and_remove_anomalies(df, cpu_threshold=90, duration_minutes=15)

    logger.info(f"After cleaning: {len(df)} data points remain")

    # 4. 特征工程
    time_features = scenario.get("features", {}).get("time_features", ["hour", "dow"])
    logger.info(f"Using time features: {time_features}")
    df = add_time_features(df, ts_col="timestamp", features=time_features)

    # 4.5 数据归一化（重要！将 CPU 从 0-100 归一化到 0-1）
    logger.info(f"CPU data before normalization: min={df['cpu'].min():.2f}, max={df['cpu'].max():.2f}, mean={df['cpu'].mean():.2f}")

    scaler = CPUScaler()
    scaler.fit(df['cpu'].values)
    df['cpu_normalized'] = scaler.transform(df['cpu'].values)

    logger.info(f"CPU data after normalization: min={df['cpu_normalized'].min():.4f}, max={df['cpu_normalized'].max():.4f}")

    # 保存 scaler（在线推理时需要用）
    os.makedirs("model", exist_ok=True)
    scaler.save("model/phase1_cpu_scaler.json")

    # 5. 构造序列（使用归一化后的 CPU）
    seq_len = scenario.get("sequence", {}).get("window_length", 60)
    logger.info(f"Using sequence window length: {seq_len} minutes")

    X, y, _ = build_sequences_single_metric(
        df,
        value_col="cpu_normalized",
        seq_len=seq_len,
        time_features=time_features
    )
    logger.info(f"Built {len(X)} sequences of shape {X.shape}")

    if len(X) == 0:
        logger.error("No sequences generated! Check if data is sufficient.")
        return

    # 6. 划分训练/验证集（按时间切分，80/20）
    split_idx = int(len(X) * 0.8)
    X_train, X_val = X[:split_idx], X[split_idx:]
    y_train, y_val = y[:split_idx], y[split_idx:]

    logger.info(f"Train: {len(X_train)} samples, Val: {len(X_val)} samples")

    X_train_tensor = torch.tensor(X_train, dtype=torch.float32)
    y_train_tensor = torch.tensor(y_train, dtype=torch.float32)
    X_val_tensor = torch.tensor(X_val, dtype=torch.float32)
    y_val_tensor = torch.tensor(y_val, dtype=torch.float32)

    train_dataset = TensorDataset(X_train_tensor, y_train_tensor)
    train_loader = DataLoader(train_dataset, batch_size=128, shuffle=True)

    # 7. 训练模型
    model = LSTMPredictor(input_dim=X.shape[-1])
    optimizer = torch.optim.Adam(model.parameters(), lr=1e-3)
    criterion = nn.MSELoss()

    # 从配置读取 epochs
    epochs = scenario.get("train", {}).get("epochs", 20)
    best_val_loss = float('inf')
    best_model_state = None

    logger.info(f"Starting training for {epochs} epochs...")

    for epoch in range(epochs):
        # Training
        model.train()
        total_train_loss = 0.0
        for batch_X, batch_y in train_loader:
            optimizer.zero_grad()
            pred = model(batch_X)
            loss = criterion(pred, batch_y)
            loss.backward()
            optimizer.step()
            total_train_loss += loss.item() * len(batch_X)

        avg_train_loss = total_train_loss / len(train_dataset)

        # Validation
        model.eval()
        with torch.no_grad():
            val_pred = model(X_val_tensor)
            val_loss = criterion(val_pred, y_val_tensor).item()

        logger.info(f"[Epoch {epoch+1}/{epochs}] Train Loss: {avg_train_loss:.6f}, Val Loss: {val_loss:.6f}")

        # 保存最优模型
        if val_loss < best_val_loss:
            best_val_loss = val_loss
            best_model_state = model.state_dict().copy()
            logger.info(f"  -> New best model (val_loss={val_loss:.6f})")

    # 8. 保存最优模型
    if best_model_state is not None:
        model.load_state_dict(best_model_state)

    os.makedirs("model", exist_ok=True)
    model_path = "model/phase1_lstm_cpu.pt"
    torch.save(model.state_dict(), model_path)
    logger.info(f"=== Training completed! Model saved to {model_path} ===")


if __name__ == "__main__":
    main()
