from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    mysql_host: str = os.getenv("MYSQL_HOST", "localhost")
    mysql_port: int = int(os.getenv("MYSQL_PORT", "3306"))
    mysql_database: str = os.getenv("MYSQL_DATABASE", "college_explorer")
    mysql_user: str = os.getenv("MYSQL_USER", "college_app")
    mysql_password: str = os.getenv("MYSQL_PASSWORD", "college_app_password")
    mongo_host: str = os.getenv("MONGO_HOST", "localhost")
    mongo_port: int = int(os.getenv("MONGO_PORT", "27017"))
    mongo_user: str = os.getenv("MONGO_INITDB_ROOT_USERNAME", "college_admin")
    mongo_password: str = os.getenv("MONGO_INITDB_ROOT_PASSWORD", "college_mongo_password")
    mongo_database: str = os.getenv("MONGO_DATABASE", "college_explorer")


SETTINGS = Settings()

