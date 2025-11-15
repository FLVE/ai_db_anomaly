"""
online.core.scoring

根据 residual 和时间桶 μ/σ 计算 score
"""

from typing import Dict
import logging

logger = logging.getLogger(__name__)


def compute_score_for_bucket(
    residual: float,
    bucket_key: str,
    bucket_stats: Dict[str, dict]
) -> float:
    """
    计算异常评分，使用三级fallback策略

    Args:
        residual: 残差 (actual_cpu - pred_cpu)
        bucket_key: 时间桶key，格式为 "hour-dow"
        bucket_stats: 桶统计字典，包含 μ 和 σ

    Returns:
        异常评分 score = |residual - μ| / σ
    """
    # 解析bucket_key
    parts = bucket_key.split("-")
    if len(parts) != 2:
        logger.error(f"Invalid bucket_key format: {bucket_key}")
        return 0.0

    try:
        hour = int(parts[0])
        dow = int(parts[1])
    except ValueError:
        logger.error(f"Cannot parse bucket_key: {bucket_key}")
        return 0.0

    # 策略1: 尝试使用 (hour, dow) 桶
    stat = bucket_stats.get(bucket_key)
    if stat is not None:
        return _calculate_score(residual, stat["mu"], stat["sigma"], f"(hour={hour}, dow={dow})")

    # 策略2: fallback到hour-only桶
    hour_key = f"hour-{hour}"
    stat = bucket_stats.get(hour_key)
    if stat is not None:
        logger.debug(f"Fallback to hour-only bucket: {hour_key}")
        return _calculate_score(residual, stat["mu"], stat["sigma"], f"hour={hour}")

    # 策略3: fallback到全局桶
    stat = bucket_stats.get("global")
    if stat is not None:
        logger.debug(f"Fallback to global bucket")
        return _calculate_score(residual, stat["mu"], stat["sigma"], "global")

    # 如果所有桶都不存在，返回基于原始残差的保守评分
    logger.warning(f"No bucket stats found for {bucket_key}, using raw residual")
    # 使用一个默认σ（例如0.05）来计算评分
    default_sigma = 0.05
    return abs(residual) / default_sigma


def _calculate_score(residual: float, mu: float, sigma: float, bucket_name: str) -> float:
    """
    计算实际的score值

    Args:
        residual: 残差
        mu: 桶的均值
        sigma: 桶的标准差
        bucket_name: 桶名称（用于日志）

    Returns:
        score值
    """
    # 确保sigma不会太小，避免除零或过大的score
    if sigma < 1e-4:
        sigma = 0.05
        logger.debug(f"Sigma too small for {bucket_name}, using default 0.05")

    score = abs(residual - mu) / sigma
    logger.debug(f"Score calculation [{bucket_name}]: residual={residual:.4f}, mu={mu:.4f}, sigma={sigma:.4f}, score={score:.2f}")

    return score
