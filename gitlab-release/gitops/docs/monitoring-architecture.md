# Monitoring architecture

This is the Part D design for the Bucket List workload in `flaskapp-lab`. Metrics and alerts are implemented in this repository. Dashboards and logs are designed here but not deployed.

## Components

```text
           flaskapp-lab                                  monitoring
 ┌──────────────────────────────┐        ┌─────────────────────────────────────────┐
 │ flaskapp pods  /metrics ◄────┼────────┤ Prometheus ◄── ServiceMonitor, rules    │
 │   (Gunicorn, 2 workers each) │ scrape │     │          from the monitoring chart │
 │ mysql-0                      │        │     ├──► Alertmanager                   │
 └──────────────────────────────┘        │     └──► Grafana (dashboards)           │
                                         │ kube-state-metrics, node-exporter       │
                                         └─────────────────────────────────────────┘
```

| Part | Source | Delivered by |
| --- | --- | --- |
| Prometheus, Alertmanager, Grafana, kube-state-metrics, node-exporter | kube-prometheus-stack, release `monitoring` | Helm, once at bootstrap, like Argo CD and ingress-nginx |
| Flask request metrics on `/metrics` | `prometheus-flask-exporter` in the Flask image | The application pipeline |
| ServiceMonitor and PrometheusRule | `monitoring/` chart | Argo CD Application `monitoring-lab` |

## Signals

**Metrics (implemented).** Flask exports `flask_http_request_total` by method and status, and `flask_http_request_duration_seconds` by endpoint, method and status. Each pod runs two Gunicorn workers. The exporter's multiprocess mode keeps per-worker files in `PROMETHEUS_MULTIPROC_DIR` and sums them on each scrape, so counters do not jump between workers. Liveness and readiness requests are excluded so that probes do not hide real errors. Unknown paths are grouped under one endpoint label to keep series bounded. CPU and memory come from the kubelet and cAdvisor through kube-prometheus-stack.

**Alerts (implemented).**

| Alert | Condition | Severity |
| --- | --- | --- |
| `PodNotReady` | A Pending or Running pod in the namespace has `Ready=false` for 2 minutes | warning |
| `FlaskHighErrorRate` | Over 5% of Flask requests return 5xx, measured over 5 minutes, for 2 minutes | critical |

The alerts cover two kinds of failure. When MySQL is unreachable, Flask readiness fails, the pods leave the Service, and `PodNotReady` fires. When the database is reachable but requests fail, the pods stay ready and `FlaskHighErrorRate` fires. The GitOps README shows how to trigger each one. Alerts reach Alertmanager. No receiver is configured in the lab, so they are viewed in the Prometheus and Alertmanager UIs.

**Dashboards (design).** kube-prometheus-stack ships Grafana with workload dashboards for CPU and memory. A Bucket List dashboard would add these panels:

| Panel | Query |
| --- | --- |
| Request rate | `sum by (status) (rate(flask_http_request_total{namespace="flaskapp-lab"}[5m]))` |
| 5xx ratio | `sum(rate(flask_http_request_total{namespace="flaskapp-lab",status=~"5.."}[5m])) / sum(rate(flask_http_request_total{namespace="flaskapp-lab"}[5m]))` |
| p95 latency | `histogram_quantile(0.95, sum by (le) (rate(flask_http_request_duration_seconds_bucket{namespace="flaskapp-lab"}[5m])))` |
| CPU and memory | `container_cpu_usage_seconds_total` and `container_memory_working_set_bytes` for `flaskapp` and `mysql` |

It would be committed as a ConfigMap labelled `grafana_dashboard: "1"` in the `monitoring/` chart, which the Grafana sidecar loads.

**Logs (design).** Gunicorn writes access logs to stdout, and Flask logs database failures without connection details. A lab log stack would be Loki with Grafana Alloy as a DaemonSet that reads container logs from each node. Flask would log JSON lines with method, path, status and duration, so that log queries match the metric labels.

## Security

- `/metrics` is served on the Flask port. The Ingress routes only `/flask`, so it is not reachable through the Ingress. With the NodePort bonus enabled, it is reachable on port 30080, which exposes request counts only.
- The Flask NetworkPolicy admits Prometheus only from pods labelled `app.kubernetes.io/name: prometheus` in the `monitoring` namespace. With the NodePort enabled, the policy already admits every source on port 8000.
- The metrics and alerts carry no credentials. The demo checks the workload logs for both MySQL passwords.

## Limits

- One Prometheus replica with no long-term storage. Data is lost if its pod is rescheduled without a persistent volume.
- No alert receivers, and Grafana and Loki are not deployed.
- The live demo checks that `/metrics` serves counters, but does not install kube-prometheus-stack. The ServiceMonitor and alerts are verified by hand, following the GitOps README.
