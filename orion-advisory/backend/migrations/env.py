from alembic import context
from sqlalchemy import create_engine

from app.configuration import settings
from app.models import entities  # noqa: F401  (registers tables)
from app.models.db import Base

url = context.config.get_main_option("sqlalchemy.url") or settings.database_url()
with create_engine(url).connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata, render_as_batch=False)
    with context.begin_transaction():
        context.run_migrations()
