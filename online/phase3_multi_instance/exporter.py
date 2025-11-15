"""
Phase3: 多实例 Prometheus Metrics Exporter

职责：
- 为多个实例提供AI异常检测服务
- 每个实例独立预测并暴露指标
- 支持 per_instance 和 global 两种基线策略
- 暴露带 instanceid 标签的 Prometheus 指标
"""

import yaml
import logging
from flask import Flask
from prometheus_client import Gauge, generate_latest
import torch
import pandas as pd
from datetime import datetime, timedelta, timezone

from offline.core.data_loader import PrometheusClient
from offline.core.features import add_time_features, build_sequences_single_metric
from offline.core.model_lstm import LSTMPredictor
from online.core.bucket_loader import load_bucket_stats

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

app = Flask(__name__)


# Prometheus Metrics（带 instanceid 标签）
g_actual = Gauge("db_ai_cpu_actual", "Actual CPU usage", ["instanceid"])
g_pred = Gauge("db_ai_cpu_pred", "Predicted normal CPU usage", ["instanceid"])
g_score = Gauge("db_ai_cpu_score", "AI anomaly score for CPU", ["instanceid"])
g_alert = Gauge("db_ai_cpu_alert", "Alert status (1=alerting, 0=normal)", ["instanceid"])
g_residual = Gauge("db_ai_cpu_residual", "Residual (actual - predicted)", ["instanceid"])


class MultiInstancePredictor:
    """多实例预测器"""

    def __init__(self, settings, scenario):
        self.settings = settings
        self.scenario = scenario

        # 加载模型
        model_path = settings["model"].get("phase3_path", "model/phase3_lstm_cpu.pt")
        self.model = LSTMPredictor(input_dim=5)
        self.model.load_state_dict(torch.load(model_path, map_location="cpu"))
        self.model.eval()
        logger.info(f"加载模型: {model_path}")

        # 加载基线
        baseline_path = settings["baseline"].get("phase3_path", "baseline/phase3_bucket_mu_sigma.json")
        self.bucket_stats = load_bucket_stats(baseline_path)
        logger.info(f"加载基线: {baseline_path}, 共 {len(self.bucket_stats)} 个桶")

        # 基线策略
        self.strategy = scenario['baseline'].get('strategy', 'per_instance')
        logger.info(f"基线策略: {self.strategy}")

        # Prometheus客户端
        self.prom = PrometheusClient(base_url=settings["prometheus"]["url"])

        # 指标配置
        self.metric_name = scenario['metric']['name']
        self.step = scenario['metric']['step']

        # 告警阈值
        self.score_threshold = settings["alert"]["score_threshold"]
        self.cpu_threshold = settings["alert"]["cpu_threshold"]

        logger.info(f"告警阈值: score > {self.score_threshold}, CPU > {self.cpu_threshold}")

    def fetch_last_60min(self, instanceid: str) -> pd.DataFrame:
        """拉取指定实例最近60分钟数据"""
        now = datetime.now(timezone.utc)
        start = now - timedelta(minutes=60)

        start_str = start.isoformat()
        end_str = now.isoformat()

        try:
            df = self.prom.query_range(
                metric=self.metric_name,
                instanceid=instanceid,
                start=start_str,
                end=end_str,
                step=self.step
            )

            if df.empty:
                logger.warning(f"实例 {instanceid}: 未获取到数据")
                return pd.DataFrame()

            # 确保按时间排序
            df = df.sort_values("timestamp").reset_index(drop=True)
            return df

        except Exception as e:
            logger.error(f"实例 {instanceid}: 数据拉取失败 - {e}")
            return pd.DataFrame()

    def get_bucket_key(self, instanceid: str, hour: int, dow: int) -> str:
        """根据策略生成bucket查询key"""
        if self.strategy == "per_instance":
            # 三级fallback: instance|hour-dow -> instance|hour-X -> instance|global -> global
            return f"{instanceid}|{hour}-{dow}"
        else:
            # global策略：hour-dow -> hour-X -> global
            return f"{hour}-{dow}"

    def compute_score(self, instanceid: str, residual: float, hour: int, dow: int) -> float:
        """计算异常评分，支持fallback"""
        # 尝试主桶
        bucket_key = self.get_bucket_key(instanceid, hour, dow)
        stat = self.bucket_stats.get(bucket_key)

        if stat:
            mu = stat['mu']
            sigma = max(stat['sigma'], 0.05)
            score = abs(residual - mu) / sigma
            logger.debug(f"实例 {instanceid}: 使用主桶 {bucket_key}, score={score:.2f}")
            return score

        # Fallback 1: hour-only桶
        if self.strategy == "per_instance":
            hour_key = f"{instanceid}|hour-{hour}"
        else:
            hour_key = f"hour-{hour}"

        stat = self.bucket_stats.get(hour_key)
        if stat:
            mu = stat['mu']
            sigma = max(stat['sigma'], 0.05)
            score = abs(residual - mu) / sigma
            logger.debug(f"实例 {instanceid}: Fallback到hour桶 {hour_key}, score={score:.2f}")
            return score

        # Fallback 2: 实例级global (per_instance策略)
        if self.strategy == "per_instance":
            inst_global_key = f"{instanceid}|global"
            stat = self.bucket_stats.get(inst_global_key)
            if stat:
                mu = stat['mu']
                sigma = max(stat['sigma'], 0.05)
                score = abs(residual - mu) / sigma
                logger.debug(f"实例 {instanceid}: Fallback到实例global桶, score={score:.2f}")
                return score

        # Fallback 3: 全局global
        stat = self.bucket_stats.get("global")
        if stat:
            mu = stat['mu']
            sigma = max(stat['sigma'], 0.05)
            score = abs(residual - mu) / sigma
            logger.debug(f"实例 {instanceid}: Fallback到全局global桶, score={score:.2f}")
            return score

        # 最终fallback：使用默认值
        logger.warning(f"实例 {instanceid}: 所有bucket均不可用，使用默认计算")
        return abs(residual) / 0.05

    def predict(self, instanceid: str) -> dict:
        """对单个实例进行预测"""
        try:
            # 1. 拉取数据
            df = self.fetch_last_60min(instanceid)

            if df.empty or len(df) < 60:
                logger.warning(f"实例 {instanceid}: 数据不足60条，无法预测")
                return None

            # 2. 特征工程
            df = add_time_features(df, ts_col="timestamp")

            # 3. 构造序列
            X, y, ts_list = build_sequences_single_metric(df, value_col="cpu", seq_len=60)

            if len(X) == 0:
                logger.warning(f"实例 {instanceid}: 未生成有效序列")
                return None

            # 取最后一个序列（最新数据）
            X_last = X[-1:]
            actual_cpu = y[-1]
            ts_last = ts_list[-1]

            # 4. LSTM 预测
            with torch.no_grad():
                pred_cpu = self.model(torch.tensor(X_last, dtype=torch.float32)).item()

            # 5. 计算残差
            residual = actual_cpu - pred_cpu

            # 6. 计算异常评分
            hour = ts_last.hour
            dow = ts_last.dayofweek
            score = self.compute_score(instanceid, residual, hour, dow)

            # 7. 判断告警
            alert = (score > self.score_threshold) and (actual_cpu > self.cpu_threshold)

            logger.info(f"实例 {instanceid}: CPU={actual_cpu:.4f}, Pred={pred_cpu:.4f}, "
                       f"Score={score:.2f}, Alert={alert}")

            return {
                "actual_cpu": actual_cpu,
                "pred_cpu": pred_cpu,
                "residual": residual,
                "score": score,
                "alert": 1 if alert else 0
            }

        except Exception as e:
            logger.error(f"实例 {instanceid}: 预测失败 - {e}")
            return None


# 全局预测器
predictor = None


@app.route("/metrics")
def metrics():
    """暴露多实例指标"""
    global predictor

    # 获取所有实例ID
    instances = predictor.scenario['instances']
    instance_ids = [inst['id'] for inst in instances]

    # 对每个实例进行预测并更新指标
    for inst_id in instance_ids:
        result = predictor.predict(inst_id)

        if result:
            g_actual.labels(instanceid=inst_id).set(result["actual_cpu"])
            g_pred.labels(instanceid=inst_id).set(result["pred_cpu"])
            g_score.labels(instanceid=inst_id).set(result["score"])
            g_alert.labels(instanceid=inst_id).set(result["alert"])
            g_residual.labels(instanceid=inst_id).set(result["residual"])
        else:
            # 预测失败时，保持原有值或设为NaN
            logger.warning(f"实例 {inst_id}: 预测失败，跳过指标更新")

    return generate_latest()


@app.route("/health")
def health():
    """健康检查"""
    return {"status": "ok", "service": "phase3_multi_instance_exporter"}


def main():
    global predictor

    # 加载配置
    with open("config/settings.yaml", "r") as f:
        settings = yaml.safe_load(f)
    with open("config/scenarios/phase3.yaml", "r") as f:
        scenario = yaml.safe_load(f)

    # 初始化预测器
    logger.info("=== Phase3 Multi-Instance Exporter 启动 ===")
    instances = scenario['instances']
    logger.info(f"将监控 {len(instances)} 个实例:")
    for inst in instances:
        logger.info(f"  - {inst['id']}: {inst.get('description', 'N/A')}")

    predictor = MultiInstancePredictor(settings, scenario)

    # 启动Flask服务
    port = settings.get("exporter", {}).get("port", 8080)
    logger.info(f"Exporter 监听端口: {port}")
    logger.info(f"访问 http://localhost:{port}/metrics 查看指标")

    app.run(host="0.0.0.0", port=port)


if __name__ == "__main__":
    main()
