"""
Phase1 Prometheus Exporter

- 调用 Phase1Predictor
- 暴露 /metrics （db_ai_cpu_pred, db_ai_cpu_score, db_ai_cpu_actual, db_ai_cpu_alert）
"""

from flask import Flask, Response
from prometheus_client import CollectorRegistry, Gauge, generate_latest
import logging
import os
from datetime import datetime

from online.core.predictor import Phase1Predictor

# 配置日志：同时输出到文件和控制台
os.makedirs("logs", exist_ok=True)
log_file = f"logs/exporter_{datetime.now().strftime('%Y%m%d')}.log"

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

app = Flask(__name__)

# 初始化predictor（全局，避免每次请求重新加载模型）
try:
    predictor = Phase1Predictor()
    logger.info("Phase1Predictor initialized successfully")
except Exception as e:
    logger.error(f"Failed to initialize predictor: {e}")
    predictor = None


@app.route("/metrics")
def metrics():
    """
    Prometheus metrics endpoint
    暴露AI异常检测相关指标
    """
    registry = CollectorRegistry()

    # 定义指标
    g_actual = Gauge("db_ai_cpu_actual", "Actual CPU usage", ["instanceid"], registry=registry)
    g_pred = Gauge("db_ai_cpu_pred", "Predicted normal CPU usage", ["instanceid"], registry=registry)
    g_score = Gauge("db_ai_cpu_score", "AI anomaly score for CPU", ["instanceid"], registry=registry)
    g_alert = Gauge("db_ai_cpu_alert", "Alert status (1=alerting, 0=normal)", ["instanceid"], registry=registry)
    g_residual = Gauge("db_ai_cpu_residual", "Residual (actual - predicted)", ["instanceid"], registry=registry)

    if predictor is None:
        logger.error("Predictor not initialized, returning empty metrics")
        output = generate_latest(registry)
        return Response(output, mimetype="text/plain")

    try:
        # 调用预测方法
        result = predictor.predict()

        if "error" in result:
            logger.error(f"Prediction error: {result['error']}")
        else:
            # 提取结果
            inst = result["instanceid"]
            actual_cpu = result["actual_cpu"]
            pred_cpu = result["pred_cpu"]
            score = result["score"]
            alert = result["alert"]
            residual = result["residual"]

            # 设置指标值
            g_actual.labels(instanceid=inst).set(actual_cpu)
            g_pred.labels(instanceid=inst).set(pred_cpu)
            g_score.labels(instanceid=inst).set(score)
            g_alert.labels(instanceid=inst).set(1 if alert else 0)
            g_residual.labels(instanceid=inst).set(residual)

            logger.debug(f"Metrics updated: instanceid={inst}, cpu={actual_cpu:.3f}, score={score:.2f}, alert={alert}")

    except Exception as e:
        logger.error(f"Error during prediction: {e}", exc_info=True)

    output = generate_latest(registry)
    return Response(output, mimetype="text/plain")


@app.route("/health")
def health():
    return "OK", 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
