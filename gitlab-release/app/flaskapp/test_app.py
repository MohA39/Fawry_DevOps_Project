import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pymysql

import app as bucket_list


def test_liveness_works_without_database(monkeypatch):
    monkeypatch.delenv("MYSQL_DATABASE_PASSWORD", raising=False)
    client = bucket_list.app.test_client()
    assert client.get("/healthz").status_code == 200
    assert client.get("/readyz").status_code == 503


def test_database_error_response_does_not_expose_error(monkeypatch):
    connection = MagicMock(side_effect=pymysql.OperationalError("private-details"))
    monkeypatch.setattr(bucket_list, "connect", connection)
    response = bucket_list.app.test_client().get("/flask")
    assert response.status_code == 503
    assert b"private-details" not in response.data


def test_validates_and_writes_a_wish(monkeypatch):
    connection = MagicMock()
    connection.__enter__.return_value = connection
    cursor = connection.cursor.return_value.__enter__.return_value
    connect = MagicMock(return_value=connection)
    monkeypatch.setattr(bucket_list, "connect", connect)
    client = bucket_list.app.test_client()
    assert client.post("/flask", data={"title": " "}).status_code == 400
    connect.assert_not_called()
    assert client.post("/flask", data={"title": "Visit Cairo"}).status_code == 303
    cursor.callproc.assert_called_once_with("sp_addWish", ("Visit Cairo", "", 0))
    connection.commit.assert_called_once()


def test_lists_escaped_wishes(monkeypatch):
    connection = MagicMock()
    connection.__enter__.return_value = connection
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchall.return_value = [{"wish_title": "<Cairo>", "wish_description": "Trip"}]
    monkeypatch.setattr(bucket_list, "connect", lambda: connection)
    response = bucket_list.app.test_client().get("/flask")
    assert b"&lt;Cairo&gt;" in response.data
    cursor.callproc.assert_called_once_with("sp_GetWishByUser", (0,))


def test_metrics_count_requests_but_not_probes():
    client = bucket_list.app.test_client()
    client.get("/healthz")
    client.get("/readyz")
    client.get("/")
    response = client.get("/metrics")
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert 'flask_http_request_total{method="GET",status="302"}' in body
    assert 'endpoint="health"' not in body
    assert 'endpoint="readiness"' not in body


def test_metrics_aggregate_in_gunicorn_multiprocess_mode(tmp_path):
    # The image sets PROMETHEUS_MULTIPROC_DIR, which prometheus_client reads at import time.
    script = "\n".join([
        "import app",
        "client = app.app.test_client()",
        "client.get('/')",
        "body = client.get('/metrics').get_data(as_text=True)",
        "assert type(app.metrics).__name__ == 'GunicornInternalPrometheusMetrics'",
        "assert 'flask_http_request_total{method=\"GET\",status=\"302\"} 1.0' in body, body",
    ])
    env = {**os.environ, "PROMETHEUS_MULTIPROC_DIR": str(tmp_path)}
    subprocess.run([sys.executable, "-c", script], cwd=Path(__file__).parent, env=env, check=True)
