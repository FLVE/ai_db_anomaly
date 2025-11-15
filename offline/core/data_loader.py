"""
offline.core.data_loader

通用数据加载模块：
- 从 Prometheus 拉取历史监控数据
- 或从本地 CSV 加载
"""

from typing import List, Optional
import pandas as pd
import requests
from datetime import datetime
import logging

logger = logging.getLogger(__name__)


class PrometheusClient:
    def __init__(self, base_url: str):
        self.base_url = base_url

    def query_range(
        self,
        metric: str,
        instanceid: str,
        start: str,
        end: str,
        step: str = "5s",
    ) -> pd.DataFrame:
        """
        从 Prometheus 查询指定时间范围的指标数据
        自动处理Prometheus的11,000点限制，必要时分批查询

        Args:
            metric: 指标名称，如 "cdb_cpu_use_rate"
            instanceid: 实例ID
            start: 开始时间（ISO格式字符串或Unix时间戳）
            end: 结束时间（ISO格式字符串或Unix时间戳）
            step: 查询步长，默认5s

        Returns:
            DataFrame: [timestamp, instanceid, value] 列
        """
        # 构造PromQL查询
        query = f'{metric}{{instanceid="{instanceid}"}}'

        # 转换时间格式为Unix时间戳
        start_ts = self._parse_time(start)
        end_ts = self._parse_time(end)

        # 处理step参数：转换为秒数（数字格式）
        if isinstance(step, str) and step.endswith('s'):
            step_value = int(step[:-1])  # "60s" -> 60
        elif isinstance(step, str) and step.endswith('m'):
            step_value = int(step[:-1]) * 60  # "1m" -> 60
        else:
            step_value = int(step) if isinstance(step, str) else step

        # 计算会产生多少个数据点
        time_range = end_ts - start_ts
        expected_points = int(time_range / step_value)

        # Prometheus限制：11,000个点
        MAX_POINTS = 11000
        SAFE_POINTS = 10000  # 留一些余量

        # 如果预计数据点超过限制，分批查询
        if expected_points > SAFE_POINTS:
            logger.info(f"Expected {expected_points} points exceeds limit, splitting into batches...")
            return self._query_range_in_batches(query, instanceid, start_ts, end_ts, step_value, SAFE_POINTS)

        # 正常查询（不超过限制）
        return self._execute_single_query(query, instanceid, start_ts, end_ts, step_value)

    def _execute_single_query(
        self,
        query: str,
        instanceid: str,
        start_ts: float,
        end_ts: float,
        step_value: int
    ) -> pd.DataFrame:
        """
        执行单次Prometheus查询

        Args:
            query: PromQL查询语句
            instanceid: 实例ID
            start_ts: 开始Unix时间戳
            end_ts: 结束Unix时间戳
            step_value: 步长（秒）

        Returns:
            DataFrame: [timestamp, instanceid, value] 列
        """
        url = f"{self.base_url}/api/v1/query_range"
        params = {
            "query": query,
            "start": start_ts,
            "end": end_ts,
            "step": step_value
        }

        try:
            logger.debug(f"Querying: {query} from {start_ts} to {end_ts}, step={step_value}")

            response = requests.get(url, params=params, timeout=30)

            if response.status_code != 200:
                logger.error(f"Prometheus returned {response.status_code}")
                logger.error(f"Response text: {response.text[:500]}")
                response.raise_for_status()

            data = response.json()

            if data.get("status") != "success":
                error_msg = data.get('error', 'Unknown error')
                error_type = data.get('errorType', 'Unknown')
                logger.error(f"Prometheus query failed: [{error_type}] {error_msg}")
                raise ValueError(f"Prometheus query failed: {error_msg}")

            results = data["data"]["result"]

            if not results:
                logger.warning(f"No data found for {query}")
                return pd.DataFrame(columns=["timestamp", "instanceid", "value"])

            # 提取时间序列数据
            rows = []
            for result in results:
                inst_id = result["metric"].get("instanceid", instanceid)
                for timestamp, value in result["values"]:
                    rows.append({
                        "timestamp": pd.to_datetime(timestamp, unit='s'),
                        "instanceid": inst_id,
                        "value": float(value)
                    })

            df = pd.DataFrame(rows)
            return df

        except requests.RequestException as e:
            logger.error(f"Failed to query Prometheus: {e}")
            raise

    def _query_range_in_batches(
        self,
        query: str,
        instanceid: str,
        start_ts: float,
        end_ts: float,
        step_value: int,
        max_points_per_batch: int
    ) -> pd.DataFrame:
        """
        分批查询大时间范围的数据

        Args:
            query: PromQL查询语句
            instanceid: 实例ID
            start_ts: 开始Unix时间戳
            end_ts: 结束Unix时间戳
            step_value: 步长（秒）
            max_points_per_batch: 每批最大数据点数

        Returns:
            DataFrame: 合并后的数据
        """
        # 计算每批的时间跨度
        batch_duration = max_points_per_batch * step_value

        all_dfs = []
        current_start = start_ts

        batch_num = 0
        while current_start < end_ts:
            batch_num += 1
            current_end = min(current_start + batch_duration, end_ts)

            logger.info(f"Batch {batch_num}: querying {pd.to_datetime(current_start, unit='s')} to {pd.to_datetime(current_end, unit='s')}")

            # 查询当前批次
            df_batch = self._execute_single_query(query, instanceid, current_start, current_end, step_value)

            if not df_batch.empty:
                all_dfs.append(df_batch)
                logger.info(f"Batch {batch_num}: fetched {len(df_batch)} points")

            # 移动到下一批（注意：overlap避免丢失边界点）
            current_start = current_end

        # 合并所有批次
        if not all_dfs:
            logger.warning("No data fetched from any batch")
            return pd.DataFrame(columns=["timestamp", "instanceid", "value"])

        df_combined = pd.concat(all_dfs, ignore_index=True)

        # 去重（按timestamp）并排序
        df_combined = df_combined.drop_duplicates(subset=["timestamp"]).sort_values("timestamp").reset_index(drop=True)

        logger.info(f"Combined {len(all_dfs)} batches, total {len(df_combined)} unique data points")

        return df_combined

    def _parse_time(self, time_str: str) -> float:
        """
        解析时间字符串为Unix时间戳

        Args:
            time_str: ISO格式时间字符串或Unix时间戳字符串

        Returns:
            Unix时间戳（秒）
        """
        # 如果已经是数字（Unix时间戳），直接返回
        try:
            return float(time_str)
        except ValueError:
            pass

        # 尝试解析ISO格式时间
        try:
            dt = pd.to_datetime(time_str)
            return dt.timestamp()
        except Exception as e:
            raise ValueError(f"Invalid time format: {time_str}. Expected ISO format or Unix timestamp. Error: {e}")


def load_cpu_history(
    prom: PrometheusClient,
    instanceid: str,
    metric: str,
    start: str,
    end: str,
    step: str = "5s",
) -> pd.DataFrame:
    """
    加载某实例的 CPU 历史数据（Phase 1 用）。
    返回 DataFrame: [timestamp, instanceid, cpu]
    """
    df = prom.query_range(metric=metric, instanceid=instanceid, start=start, end=end, step=step)

    # 规范化列名为 timestamp, instanceid, cpu
    if not df.empty:
        df = df.rename(columns={"value": "cpu"})
        # 按时间排序，确保数据连续性
        df = df.sort_values("timestamp").reset_index(drop=True)

    return df
