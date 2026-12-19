from contextlib import contextmanager
from sqlalchemy import create_engine, URL
from psycopg.rows import dict_row, tuple_row


class AppDatabase:
    def __init__(self, settings):
        self.settings = settings
        self._engine = None

    @contextmanager
    def connect(self):
        if self._engine is None:
            kw = self.settings.db_kwargs()
            url = URL.create('postgresql+psycopg', username=kw['user'], password=kw['password'],
                             host=kw['host'], port=kw['port'], database=kw['dbname'])
            self._engine = create_engine(url, pool_pre_ping=True, pool_size=5,
                connect_args={'connect_timeout': 5})
        proxy = self._engine.raw_connection()
        conn = proxy.driver_connection
        conn.row_factory = dict_row
        try:
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.row_factory = tuple_row
            proxy.close()

    def close(self):
        if self._engine:
            self._engine.dispose()
