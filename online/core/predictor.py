"""
online.core.predictor

核心预测逻辑：
- 拉最近 60 分钟指标
- 特征工程
- LSTM 预测
- 残差 + score 计算
"""

from typing import Dict
import torch
import numpy as np
import pandas as pd
from datetime import datetime, timedelta
import logging

logger = logging.getLogger(__name__)

from offline.core.data_loader import PrometheusClient, load_cpu_history
from offline.core.features import add_time_features, build_sequences_single_metric
from offline.core.model_lstm import LSTMPredictor
from offline.core.scaler import CPUScaler
from offline.core.config_loader import load_yaml_with_env
from online.core.bucket_loader import load_bucket_stats, get_bucket_key
from online.core.scoring import compute_score_for_bucket


class Phase1Predictor:
    def __init__(self, settings_path: str = "config/settings.yaml", scenario_path: str = "config/scenarios/phase1.yaml"):
        self.settings_path = settings_path
        self.scenario_path = scenario_path

        # 加载配置
        self._load_config()

        # 初始化 Prometheus 客户端
        self.prom = PrometheusClient(base_url=self.settings["prometheus"]["url"])
        self.instance_id = self.scenario["instance"]["id"]
        self.metric = self.scenario["metric"]["name"]

        # 加载模型、scaler 和基线
        self._load_model_and_baseline()

    def _load_config(self):
        """加载配置文件（支持环境变量替换）"""
        self.settings = load_yaml_with_env(self.settings_path)
        self.scenario = load_yaml_with_env(self.scenario_path)

        # 读取配置
        self.time_features = self.scenario.get("features", {}).get("time_features", ["hour", "dow"])
        self.seq_len = self.scenario.get("sequence", {}).get("window_length", 60)
        self.input_dim = 1 + len(self.time_features) * 2

    def _load_model_and_baseline(self):
        """加载模型、scaler 和基线（可重复调用实现热加载）"""
        logger.info("Loading model, scaler, and baseline...")

        # 加载 LSTM 模型
        logger.info(f"Model input_dim: {self.input_dim} (1 value + {len(self.time_features)} time features)")
        self.model = LSTMPredictor(input_dim=self.input_dim)
        model_path = self.settings["model"]["phase1_path"]
        self.model.load_state_dict(torch.load(model_path, map_location="cpu"))
        self.model.eval()
        logger.info(f"✓ Model loaded from {model_path}")

        # 加载 CPU scaler（归一化参数）
        scaler_path = "model/phase1_cpu_scaler.json"
        self.scaler = CPUScaler.load(scaler_path)
        logger.info(f"✓ Scaler loaded from {scaler_path}")

        # 加载基线统计
        baseline_path = self.settings["baseline"]["phase1_path"]
        self.bucket_stats = load_bucket_stats(baseline_path)
        logger.info(f"✓ Baseline loaded from {baseline_path}")
        logger.info("All components loaded successfully")

    def reload_model(self):
        """
        热加载模型（无需重启服务）

        使用场景：
        1. 重新训练模型后
        2. 更新基线后
        3. 修改配置后

        Returns:
            bool: 是否加载成功
        """
        try:
            logger.info("=" * 60)
            logger.info("🔄 Reloading model, scaler, and baseline...")

            # 重新加载配置
            self._load_config()

            # 重新加载模型和基线
            self._load_model_and_baseline()

            logger.info("✅ Reload completed successfully")
            logger.info("=" * 60)
            return True
        except Exception as e:
            logger.error(f"❌ Reload failed: {e}")
            logger.error("Keeping old model in memory")
            return False

    def fetch_last_window(self) -> pd.DataFrame:
        """
        获取最近一个窗口长度的CPU数据
        注意：Prometheus使用UTC时间，需要使用UTC时区

        Returns:
            DataFrame: 包含 [timestamp, instanceid, cpu] 列，按时间排序
        """
        # 使用UTC时间（Prometheus默认使用UTC）
        from datetime import timezone
        now = datetime.now(timezone.utc)
        start = now - timedelta(minutes=self.seq_len)

        # 转换为ISO格式字符串
        start_str = start.isoformat()
        end_str = now.isoformat()

        logger.info(f"Fetching last {self.seq_len} minutes data (UTC): {start_str} to {end_str}")

        try:
            df = load_cpu_history(
                prom=self.prom,
                instanceid=self.instance_id,
                metric=self.metric,
                start=start_str,
                end=end_str,
                step="60s"
            )

            if df.empty:
                logger.warning("No data fetched from Prometheus")
                return df

            # 验证数据点数量
            if len(df) < self.seq_len:
                logger.warning(f"Expected {self.seq_len} data points but got {len(df)}")

            return df

        except Exception as e:
            logger.error(f"Failed to fetch last 60 minutes data: {e}")
            raise

    def predict(self) -> Dict[str, float]:
        """
        在线预测和异常评分

        Returns:
            Dict: 包含以下字段:
                - actual_cpu: 当前实际CPU值
                - pred_cpu: LSTM预测的正常CPU值
                - residual: 残差 (actual - pred)
                - score: 异常评分
                - alert: 是否告警 (bool)
                - timestamp: 预测时间戳
        """
        try:
            # 1. 获取最近一个窗口的数据
            df = self.fetch_last_window()

            if df.empty or len(df) < self.seq_len:
                logger.error(f"Insufficient data: got {len(df)} points, need {self.seq_len}")
                return {
                    "error": "Insufficient data",
                    "data_points": len(df)
                }

            # 2. 添加时间特征（使用配置的时间特征）
            df = add_time_features(df, features=self.time_features)

            # 3. 归一化 CPU 数据（使用训练时的 scaler）
            df['cpu_normalized'] = self.scaler.transform(df['cpu'].values)

            # 4. 构造序列（取最后 seq_len 个点）
            df_seq = df.tail(self.seq_len).copy()

            # 5. 构造输入序列 - 使用归一化后的 CPU + 时间特征
            from offline.core.features import get_time_feature_columns
            time_feature_cols = get_time_feature_columns(self.time_features)
            feature_cols = ["cpu_normalized"] + time_feature_cols

            X = df_seq[feature_cols].values  # (seq_len, feature_dim)
            X_tensor = torch.tensor(X, dtype=torch.float32).unsqueeze(0)  # (1, seq_len, feature_dim)

            # 6. LSTM预测（输出是归一化范围内的值）
            with torch.no_grad():
                pred_cpu_normalized = self.model(X_tensor).item()

            # 7. 反归一化预测值，还原到原始范围（0-100）
            pred_cpu = self.scaler.inverse_transform(np.array([pred_cpu_normalized]))[0]

            # 7.5 限制预测值到合理范围 [0, 100]（防止 LSTM 输出异常值）
            pred_cpu = float(np.clip(pred_cpu, 0, 100))
            logger.debug(f"Prediction after clipping: {pred_cpu:.3f}")

            # 8. 获取当前实际CPU值（最后一个点，原始值）
            actual_cpu = df_seq.iloc[-1]["cpu"]
            timestamp = df_seq.iloc[-1]["timestamp"]

            # 9. 计算残差（在原始范围计算）
            residual = actual_cpu - pred_cpu

            # 10. 获取bucket统计并计算score
            hour = timestamp.hour
            dow = timestamp.weekday()
            bucket_key = get_bucket_key(hour, dow)

            score = compute_score_for_bucket(
                residual=residual,
                bucket_key=bucket_key,
                bucket_stats=self.bucket_stats
            )

            # 11. 告警判定
            score_threshold = self.settings["alert"]["score_threshold"]
            cpu_threshold = self.settings["alert"]["cpu_threshold"]

            alert = (score > score_threshold) and (actual_cpu > cpu_threshold)

            # 10. 构造返回结果
            result = {
                "timestamp": timestamp.isoformat(),
                "instanceid": self.instance_id,
                "actual_cpu": float(actual_cpu),
                "pred_cpu": float(pred_cpu),
                "residual": float(residual),
                "score": float(score),
                "alert": bool(alert),
                "bucket_key": bucket_key
            }

            logger.info(f"Prediction: CPU={actual_cpu:.3f}, Pred={pred_cpu:.3f}, Score={score:.2f}, Alert={alert}")

            return result

        except Exception as e:
            logger.error(f"Prediction failed: {e}")
            return {"error": str(e)}
