"""
offline.core.scaler

数据归一化工具：
- 将 CPU 数据从 0-100 范围归一化到 0-1
- 保存和加载 scaler 参数
- 支持反归一化（用于预测值还原）
"""

import json
import numpy as np
from typing import Dict, Optional
import logging

logger = logging.getLogger(__name__)


class CPUScaler:
    """
    简单的 Min-Max Scaler，专门用于 CPU 百分比数据

    默认假设 CPU 范围是 0-100（百分比），归一化到 0-1
    """

    def __init__(self, min_val: float = 0.0, max_val: float = 100.0):
        """
        初始化 Scaler

        Args:
            min_val: CPU 最小值（默认 0）
            max_val: CPU 最大值（默认 100）
        """
        self.min_val = min_val
        self.max_val = max_val
        self.fitted = True

    def fit(self, data: np.ndarray) -> 'CPUScaler':
        """
        使用固定范围 [0, 100] 拟合 scaler（适用于 CPU 百分比数据）

        Args:
            data: CPU 数据数组（仅用于验证范围）

        Returns:
            self
        """
        # 固定使用 0-100 范围，不使用数据的实际最小/最大值
        # 这样可以确保反归一化后的值在合理范围内
        self.min_val = 0.0
        self.max_val = 100.0
        self.fitted = True

        # 记录数据实际范围（仅用于日志和验证）
        actual_min = float(np.min(data))
        actual_max = float(np.max(data))
        logger.info(f"Scaler fitted with fixed range: [0.0, 100.0]")
        logger.info(f"Training data actual range: [{actual_min:.2f}, {actual_max:.2f}]")

        # 验证数据是否在合理范围内
        if actual_min < -1.0 or actual_max > 105.0:
            logger.warning(f"⚠️  Training data range [{actual_min:.2f}, {actual_max:.2f}] seems abnormal for CPU percentage!")

        return self

    def transform(self, data: np.ndarray) -> np.ndarray:
        """
        归一化数据到 [0, 1] 范围

        Args:
            data: 原始 CPU 数据

        Returns:
            归一化后的数据
        """
        if not self.fitted:
            raise ValueError("Scaler not fitted yet!")

        # 避免除零
        range_val = self.max_val - self.min_val
        if range_val < 1e-6:
            logger.warning(f"Data range too small ({range_val}), returning zeros")
            return np.zeros_like(data)

        return (data - self.min_val) / range_val

    def inverse_transform(self, data: np.ndarray) -> np.ndarray:
        """
        反归一化：从 [0, 1] 还原到原始范围

        Args:
            data: 归一化后的数据

        Returns:
            原始范围的数据
        """
        if not self.fitted:
            raise ValueError("Scaler not fitted yet!")

        return data * (self.max_val - self.min_val) + self.min_val

    def fit_transform(self, data: np.ndarray) -> np.ndarray:
        """
        拟合并转换

        Args:
            data: 原始数据

        Returns:
            归一化后的数据
        """
        self.fit(data)
        return self.transform(data)

    def save(self, path: str):
        """
        保存 scaler 参数到 JSON 文件

        Args:
            path: 保存路径
        """
        params = {
            "min_val": self.min_val,
            "max_val": self.max_val,
            "fitted": self.fitted
        }

        with open(path, 'w') as f:
            json.dump(params, f, indent=2)

        logger.info(f"Scaler saved to {path}")

    @classmethod
    def load(cls, path: str) -> 'CPUScaler':
        """
        从 JSON 文件加载 scaler

        Args:
            path: 文件路径

        Returns:
            加载的 CPUScaler 实例
        """
        with open(path, 'r') as f:
            params = json.load(f)

        scaler = cls(
            min_val=params["min_val"],
            max_val=params["max_val"]
        )
        scaler.fitted = params["fitted"]

        logger.info(f"Scaler loaded from {path}: min={scaler.min_val:.2f}, max={scaler.max_val:.2f}")

        return scaler
