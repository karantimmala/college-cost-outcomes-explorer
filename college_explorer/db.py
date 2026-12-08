from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator, Sequence

import pandas as pd
import mysql.connector
from mysql.connector.pooling import MySQLConnectionPool
from pymongo import MongoClient

from college_explorer.config import SETTINGS


_mysql_pool: MySQLConnectionPool | None = None


def mysql_pool() -> MySQLConnectionPool:
    global _mysql_pool
    if _mysql_pool is None:
        _mysql_pool = MySQLConnectionPool(
            pool_name="college_explorer_pool",
            pool_size=8,
            host=SETTINGS.mysql_host,
            port=SETTINGS.mysql_port,
            database=SETTINGS.mysql_database,
            user=SETTINGS.mysql_user,
            password=SETTINGS.mysql_password,
            autocommit=False,
        )
    return _mysql_pool


@contextmanager
def mysql_connection() -> Iterator[Any]:
    connection = mysql_pool().get_connection()
    try:
        yield connection
    finally:
        connection.close()


def query_dataframe(sql: str, params: Sequence[Any] | None = None) -> pd.DataFrame:
    """Run parameterized read-only SQL and return a DataFrame."""
    with mysql_connection() as connection:
        cursor = connection.cursor(dictionary=True)
        try:
            cursor.execute(sql, tuple(params or ()))
            return pd.DataFrame(cursor.fetchall())
        finally:
            cursor.close()


def query_scalar(sql: str, params: Sequence[Any] | None = None) -> Any:
    with mysql_connection() as connection:
        cursor = connection.cursor()
        try:
            cursor.execute(sql, tuple(params or ()))
            row = cursor.fetchone()
            return row[0] if row else None
        finally:
            cursor.close()


def mongo_client() -> MongoClient:
    return MongoClient(
        host=SETTINGS.mongo_host,
        port=SETTINGS.mongo_port,
        username=SETTINGS.mongo_user,
        password=SETTINGS.mongo_password,
        authSource="admin",
        serverSelectionTimeoutMS=3000,
    )

