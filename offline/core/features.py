"""
offline.core.features

特征工程模块：
- 时间特征（hour, dow, minute 的 sin/cos 周期编码）
- 支持可配置的时间特征
- 多指标拼接（Phase 2+ 可用）
"""

import numpy as np
import pandas as pd
from typing import List


def add_time_features(
    df: pd.DataFrame,
    ts_col: str = "timestamp",
    features: List[str] = None
) -> pd.DataFrame:
    """
    添加时间周期特征

    Args:
        df: 数据 DataFrame
        ts_col: 时间戳列名
        features: 要添加的时间特征列表，可选值：
                 - 'hour': 小时 (0-23)
                 - 'dow': 星期几 (0-6, Monday=0)
                 - 'minute': 分钟 (0-59)
                 - 'dom': 月内日期 (1-31)
                 默认: ['hour', 'dow']

    Returns:
        添加了时间特征的 DataFrame
    """
    if features is None:
        features = ['hour', 'dow']  # 默认特征

    df = df.copy()
    df[ts_col] = pd.to_datetime(df[ts_col])

    # 小时特征 (0-23)
    if 'hour' in features:
        df["hour"] = df[ts_col].dt.hour
        df["hour_sin"] = np.sin(2 * np.pi * df["hour"] / 24)
        df["hour_cos"] = np.cos(2 * np.pi * df["hour"] / 24)

    # 星期特征 (0-6)
    if 'dow' in features:
        df["dow"] = df[ts_col].dt.dayofweek
        df["dow_sin"] = np.sin(2 * np.pi * df["dow"] / 7)
        df["dow_cos"] = np.cos(2 * np.pi * df["dow"] / 7)

    # 分钟特征 (0-59) - 用于捕捉小时内周期
    if 'minute' in features:
        df["minute"] = df[ts_col].dt.minute
        df["minute_sin"] = np.sin(2 * np.pi * df["minute"] / 60)
        df["minute_cos"] = np.cos(2 * np.pi * df["minute"] / 60)

    # 月内日期特征 (1-31) - 用于捕捉月度周期
    if 'dom' in features:
        df["dom"] = df[ts_col].dt.day
        df["dom_sin"] = np.sin(2 * np.pi * df["dom"] / 31)
        df["dom_cos"] = np.cos(2 * np.pi * df["dom"] / 31)

    return df


def get_time_feature_columns(features: List[str] = None) -> List[str]:
    """
    获取时间特征的列名列表（sin/cos 编码后的列名）

    Args:
        features: 时间特征列表 ['hour', 'dow', 'minute', 'dom']

    Returns:
        特征列名列表，例如 ['hour_sin', 'hour_cos', 'dow_sin', 'dow_cos']
    """
    if features is None:
        features = ['hour', 'dow']

    cols = []
    for feat in features:
        cols.extend([f"{feat}_sin", f"{feat}_cos"])

    return cols


def build_sequences_single_metric(
    df: pd.DataFrame,
    value_col: str = "cpu",
    seq_len: int = 60,
    time_features: List[str] = None
):
    """
    构造时间序列样本（单指标）

    Args:
        df: 数据 DataFrame（必须包含 value_col 和时间特征列）
        value_col: 数值列名（如 'cpu', 'cpu_normalized'）
        seq_len: 序列长度（窗口大小）
        time_features: 时间特征列表 ['hour', 'dow', 'minute', ...]
                      如果为 None，默认使用 ['hour', 'dow']

    Returns:
        X: [N, seq_len, feature_dim] - 输入序列
        y: [N] - 目标值（下一时刻的 value_col）
        timestamps: 对应 y 的 timestamp 列表
    """
    if time_features is None:
        time_features = ['hour', 'dow']

    df = df.sort_values("timestamp")

    # 构造特征列名：value_col + 时间特征的 sin/cos 编码
    feature_cols = [value_col] + get_time_feature_columns(time_features)

    # 检查所有特征列是否存在
    missing_cols = [col for col in feature_cols if col not in df.columns]
    if missing_cols:
        raise ValueError(f"缺少特征列: {missing_cols}. 请先调用 add_time_features()")

    values = df[feature_cols].values
    X, y, ts = [], [], []

    for i in range(len(values) - seq_len):
        X.append(values[i : i + seq_len])
        y.append(values[i + seq_len][0])  # 预测下一时刻的 value_col
        ts.append(df["timestamp"].iloc[i + seq_len])

    return np.array(X), np.array(y), ts
