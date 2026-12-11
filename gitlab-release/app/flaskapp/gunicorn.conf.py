from prometheus_flask_exporter.multiprocess import GunicornInternalPrometheusMetrics


def child_exit(server, worker):
    # Remove an exited worker's live gauges from the shared metrics directory.
    GunicornInternalPrometheusMetrics.mark_process_dead_on_child_exit(worker.pid)
