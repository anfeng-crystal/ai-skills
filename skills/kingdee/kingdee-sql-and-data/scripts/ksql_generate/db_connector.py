"""数据库连接工厂

支持 PostgreSQL、MySQL、Oracle、SQL Server 四种数据库。
使用统一的 DB-API 2.0 接口，调用方无需关心具体驱动。

首次连接时按需加载对应驱动，缺失时安装到用户缓存。
"""

import logging
import sys
from pathlib import Path

# 获取当前脚本所在目录（如 skills/your_skill/scripts/）
SCRIPT_DIR = Path(__file__).parent
# 将根目录加入搜索路径
sys.path.append(str(SCRIPT_DIR))
sys.path.append(str(SCRIPT_DIR.parent)) # 通常需3级返回：scripts → skill_dir → skills → root

from kingdee_db_drivers import load_driver
from models import DBConfig

logger = logging.getLogger(__name__)


def get_connection(db_config: DBConfig):
    """根据 db_type 创建数据库连接，返回 DB-API 2.0 connection 对象。"""
    db_type = (db_config.db_type or "postgresql").lower().strip()

    if db_type in ("postgresql", "postgres", "pg"):
        return _connect_postgresql(db_config)
    elif db_type in ("mysql",):
        return _connect_mysql(db_config)
    elif db_type in ("oracle",):
        return _connect_oracle(db_config)
    elif db_type in ("sqlserver", "mssql"):
        return _connect_sqlserver(db_config)
    else:
        raise ValueError(f"不支持的数据库类型: {db_type}，支持: postgresql, mysql, oracle, sqlserver")


def _connect_postgresql(cfg: DBConfig):
    psycopg2 = load_driver("psycopg2")
    return psycopg2.connect(
        host=cfg.host, port=cfg.port, database=cfg.database,
        user=cfg.username, password=cfg.password,
    )


def _connect_mysql(cfg: DBConfig):
    pymysql = load_driver("pymysql")
    return pymysql.connect(
        host=cfg.host, port=cfg.port, database=cfg.database,
        user=cfg.username, password=cfg.password,
        charset="utf8mb4",
    )


def _connect_oracle(cfg: DBConfig):
    oracledb = load_driver("oracledb")
    dsn = f"{cfg.host}:{cfg.port}/{cfg.database}"
    return oracledb.connect(user=cfg.username, password=cfg.password, dsn=dsn)


def _connect_sqlserver(cfg: DBConfig):
    pymssql = load_driver("pymssql")
    return pymssql.connect(
        server=cfg.host, port=cfg.port, database=cfg.database,
        user=cfg.username, password=cfg.password,
        charset="utf8",
    )
