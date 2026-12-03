from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


# Psycopg reads the PGHOST, PGPORT, PGDATABASE, PGUSER, and PGPASSWORD settings.
engine = create_engine(
    "postgresql+psycopg://",
    connect_args={"connect_timeout": 3},
    pool_pre_ping=True,
)
