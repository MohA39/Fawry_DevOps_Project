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
