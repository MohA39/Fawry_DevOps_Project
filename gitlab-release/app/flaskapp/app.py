import os

import pymysql
from flask import Flask, redirect, render_template, request, url_for

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024
LAB_LIST_ID = 0

if os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
    # The image runs several Gunicorn workers. They share counters through this directory.
    from prometheus_flask_exporter.multiprocess import GunicornInternalPrometheusMetrics as Metrics
else:
    from prometheus_flask_exporter import PrometheusMetrics as Metrics

# Probe requests are left out so the error-rate alert reflects real traffic only.
metrics = Metrics(app, group_by="endpoint", excluded_paths=["^/healthz$", "^/readyz$"])


class MissingDatabasePassword(Exception):
    pass


def connect():
    password = os.environ.get("MYSQL_DATABASE_PASSWORD")
    if not password:
        raise MissingDatabasePassword
    return pymysql.connect(
        host=os.environ.get("MYSQL_DATABASE_HOST", "db-service"),
        user=os.environ.get("MYSQL_DATABASE_USER", "bucketapp"),
        password=password,
        database=os.environ.get("MYSQL_DATABASE_DB", "BucketList"),
        charset="utf8mb4",
        connect_timeout=2,
        read_timeout=2,
        write_timeout=2,
        cursorclass=pymysql.cursors.DictCursor,
    )


@app.get("/healthz")
def health():
    return {"status": "ok"}


@app.get("/readyz")
def readiness():
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT wish_id FROM tbl_wish LIMIT 1")
    return {"status": "ready"}


@app.get("/")
def root():
    return redirect(url_for("bucket_list"))


@app.route("/flask", methods=["GET", "POST"])
def bucket_list():
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        if not title or len(title) > 45 or len(description) > 1000:
            return "Enter a title of 1–45 characters and a description of up to 1000 characters.", 400
        with connect() as connection, connection.cursor() as cursor:
            cursor.callproc("sp_addWish", (title, description, LAB_LIST_ID))
            connection.commit()
        return redirect(url_for("bucket_list"), code=303)

    with connect() as connection, connection.cursor() as cursor:
        cursor.callproc("sp_GetWishByUser", (LAB_LIST_ID,))
        wishes = cursor.fetchall()
    return render_template("bucket_list.html", wishes=wishes)


@app.errorhandler(pymysql.MySQLError)
@app.errorhandler(MissingDatabasePassword)
def database_unavailable(_error):
    app.logger.warning("BucketList database request failed")
    return {"status": "database unavailable"}, 503
