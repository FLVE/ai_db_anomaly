"""
Phase3: 多实例单指标 LSTM 训练

职责：
- 从配置读取多个实例ID
- 对每个实例拉取历史CPU数据
- 合并所有实例数据进行统一训练
- 保存共享模型权重到 model/phase3_lstm_cpu.pt
"""

import os
import yaml
import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, TensorDataset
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


def clean_fault_periods(df: pd.DataFrame, exclude_periods: list, instanceid: str) -> pd.DataFrame:
    """
    清除故障时段数据

    Args:
        df: 原始数据
        exclude_periods: 故障时段列表
        instanceid: 当前实例ID

    Returns:
        清洗后的数据
    """
    if not exclude_periods:
        return df

    # 筛选该实例的故障时段
    instance_periods = [p for p in exclude_periods if p.get('instanceid') == instanceid]

    if not instance_periods:
        return df

    original_len = len(df)
    mask = pd.Series([True] * len(df), index=df.index)

    for period in instance_periods:
        start = pd.to_datetime(period['start'])
        end = pd.to_datetime(period['end'])
        mask &= ~((df['timestamp'] >= start) & (df['timestamp'] <= end))
        logger.info(f"实例 {instanceid}: 排除故障时段 {start} ~ {end}, 原因: {period.get('reason', 'N/A')}")

    df_cleaned = df[mask].copy()
    removed = original_len - len(df_cleaned)
    logger.info(f"实例 {instanceid}: 清洗完成，移除 {removed} 条数据")

    return df_cleaned


def detect_and_remove_anomalies(df: pd.DataFrame, instanceid: str,
                                cpu_threshold: float = 0.9,
                                duration_minutes: int = 15) -> pd.DataFrame:
    """
    自动检测并移除明显的CPU异常时段

    Args:
        df: 原始数据
        instanceid: 实例ID
        cpu_threshold: CPU阈值（默认0.9）
        duration_minutes: 持续时间阈值（分钟，默认15）

    Returns:
        清洗后的数据
    """
    original_len = len(df)

    # 标记高CPU数据点
    high_cpu_mask = df['cpu'] > cpu_threshold

    # 找出连续高CPU时段
    df['is_high'] = high_cpu_mask
    df['group'] = (df['is_high'] != df['is_high'].shift()).cumsum()

    # 计算每个连续段的长度
    groups = df[df['is_high']].groupby('group')

    remove_groups = []
    for group_id, group_df in groups:
        duration = (group_df['timestamp'].max() - group_df['timestamp'].min()).total_seconds() / 60
        if duration >= duration_minutes:
            remove_groups.append(group_id)
            logger.info(f"实例 {instanceid}: 检测到异常时段 {group_df['timestamp'].min()} ~ {group_df['timestamp'].max()}, "
                       f"持续 {duration:.1f} 分钟, CPU 均值 {group_df['cpu'].mean():.2f}")

    # 移除异常时段
    if remove_groups:
        mask = ~df['group'].isin(remove_groups)
        df_cleaned = df[mask].copy()
    else:
        df_cleaned = df.copy()

    # 清理临时列
    df_cleaned = df_cleaned.drop(columns=['is_high', 'group'])

    removed = original_len - len(df_cleaned)
    if removed > 0:
        logger.info(f"实例 {instanceid}: 自动清洗完成，移除 {removed} 条异常数据")

    return df_cleaned


def main():
    logger.info("=== Phase3 Multi-Instance Training Started ===")

    # 1. 加载配置
    settings, scenario = load_config()

    # 2. 获取实例列表
    instances = scenario['instances']
    if not instances:
        logger.error("配置中未找到实例列表！请在 config/scenarios/phase3.yaml 中配置 instances")
        return

    instance_ids = [inst['id'] for inst in instances]
    logger.info(f"将训练 {len(instance_ids)} 个实例: {instance_ids}")

    # 3. 计算训练数据时间范围
    train_days = scenario['train']['days']
    end_time = datetime.now(timezone.utc)
    start_time = end_time - timedelta(days=train_days)

    start = start_time.isoformat()
    end = end_time.isoformat()

    logger.info(f"训练数据范围: {train_days} 天 (UTC: {start} to {end})")

    # 4. 从Prometheus加载所有实例数据
    prom = PrometheusClient(base_url=settings["prometheus"]["url"])
    metric_name = scenario['metric']['name']
    step = scenario['metric']['step']
    exclude_periods = scenario['train'].get('exclude_fault_periods', [])

    all_dfs = []

    for inst_id in instance_ids:
        logger.info(f"正在加载实例 {inst_id} 的数据...")

        try:
            df = load_cpu_history(
                prom=prom,
                instanceid=inst_id,
                metric=metric_name,
                start=start,
                end=end,
                step=step,
            )

            if df.empty:
                logger.warning(f"实例 {inst_id}: 未获取到数据，跳过")
                continue

            logger.info(f"实例 {inst_id}: 加载 {len(df)} 条原始数据")

            # 数据清洗
            df = clean_fault_periods(df, exclude_periods, inst_id)
            df = detect_and_remove_anomalies(df, inst_id)

            if len(df) < 100:
                logger.warning(f"实例 {inst_id}: 清洗后数据不足 100 条，跳过")
                continue

            # 添加实例ID列（用于后续分析，训练时不使用）
            df['instanceid'] = inst_id
            all_dfs.append(df)
            logger.info(f"实例 {inst_id}: 清洗后保留 {len(df)} 条数据")

        except Exception as e:
            logger.error(f"实例 {inst_id}: 加载数据失败 - {e}")
            continue

    if not all_dfs:
        logger.error("所有实例均未获取到有效数据！无法训练模型")
        return

    # 5. 合并所有实例数据
    logger.info(f"合并 {len(all_dfs)} 个实例的数据...")
    df_combined = pd.concat(all_dfs, ignore_index=True)
    df_combined = df_combined.sort_values('timestamp').reset_index(drop=True)

    logger.info(f"合并后总数据量: {len(df_combined)} 条")

    # 6. 特征工程
    logger.info("构造时间特征...")
    df_combined = add_time_features(df_combined, ts_col="timestamp")

    # 7. 构造滑动窗口序列
    logger.info("构造滑动窗口序列（seq_len=60）...")
    X, y, ts_list = build_sequences_single_metric(df_combined, value_col="cpu", seq_len=60)

    logger.info(f"生成 {len(X)} 个训练序列")

    if len(X) == 0:
        logger.error("未生成有效序列！无法训练")
        return

    # 8. 切分训练集和验证集（按时间 80/20）
    split_idx = int(len(X) * 0.8)
    X_train, y_train = X[:split_idx], y[:split_idx]
    X_val, y_val = X[split_idx:], y[split_idx:]

    logger.info(f"训练集: {len(X_train)} 条, 验证集: {len(X_val)} 条")

    # 9. 转换为 PyTorch DataLoader
    train_dataset = TensorDataset(
        torch.tensor(X_train, dtype=torch.float32),
        torch.tensor(y_train, dtype=torch.float32)
    )
    val_dataset = TensorDataset(
        torch.tensor(X_val, dtype=torch.float32),
        torch.tensor(y_val, dtype=torch.float32)
    )

    train_loader = DataLoader(train_dataset, batch_size=128, shuffle=True)
    val_loader = DataLoader(val_dataset, batch_size=128, shuffle=False)

    # 10. 初始化模型
    input_dim = X.shape[-1]
    model = LSTMPredictor(input_dim=input_dim)

    logger.info(f"模型输入维度: {input_dim}")
    logger.info("模型结构: LSTM(2层, hidden_size=64)")

    # 11. 训练模型
    optimizer = torch.optim.Adam(model.parameters(), lr=1e-3)
    criterion = nn.MSELoss()

    num_epochs = 20
    best_val_loss = float('inf')

    logger.info(f"开始训练，共 {num_epochs} 个 epoch...")

    for epoch in range(num_epochs):
        # 训练阶段
        model.train()
        train_loss = 0.0
        for X_batch, y_batch in train_loader:
            optimizer.zero_grad()
            y_pred = model(X_batch).squeeze()
            loss = criterion(y_pred, y_batch)
            loss.backward()
            optimizer.step()
            train_loss += loss.item()

        train_loss /= len(train_loader)

        # 验证阶段
        model.eval()
        val_loss = 0.0
        with torch.no_grad():
            for X_batch, y_batch in val_loader:
                y_pred = model(X_batch).squeeze()
                loss = criterion(y_pred, y_batch)
                val_loss += loss.item()

        val_loss /= len(val_loader)

        logger.info(f"Epoch {epoch+1}/{num_epochs}: Train Loss = {train_loss:.6f}, Val Loss = {val_loss:.6f}")

        # 保存最优模型
        if val_loss < best_val_loss:
            best_val_loss = val_loss
            os.makedirs("model", exist_ok=True)
            model_path = settings["model"].get("phase3_path", "model/phase3_lstm_cpu.pt")
            torch.save(model.state_dict(), model_path)
            logger.info(f"  → 保存最优模型到 {model_path}")

    logger.info("=== 训练完成 ===")
    logger.info(f"最优验证损失: {best_val_loss:.6f}")
    logger.info(f"模型已保存至: {model_path}")


if __name__ == "__main__":
    main()
