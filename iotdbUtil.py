"""Write ObsPy traces using either supported data model."""

from __future__ import annotations

import base64
import os
import re
from collections.abc import Mapping
from types import TracebackType
from typing import Any

_DATABASE_SEGMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _load_iotdb() -> tuple[Any, Any, Any, Any, Any]:
    try:
        from iotdb.SessionPool import PoolConfig, SessionPool  # type: ignore[import-untyped]
        from iotdb.utils.IoTDBConstants import TSDataType  # type: ignore[import-untyped]
        from iotdb.utils.Tablet import ColumnType, Tablet  # type: ignore[import-untyped]
    except ImportError as error:
        raise RuntimeError(
            "IoTDB support requires the apache-iotdb package; "
            "install requirements-iotdb.txt"
        ) from error
    return PoolConfig, SessionPool, TSDataType, Tablet, ColumnType


def _database_path(database: str) -> str:
    value = database.strip()
    parts = value.split(".")
    if parts and parts[0] == "root":
        parts = parts[1:]
    if not parts or any(not _DATABASE_SEGMENT.fullmatch(part) for part in parts):
        raise ValueError("IoTDB database must be a valid Tree path below root")
    return f"root.{'.'.join(parts)}"


def _table_database_name(database: str) -> str:
    value = database.strip()
    if value.startswith("root."):
        value = value[5:]
    if not _DATABASE_SEGMENT.fullmatch(value):
        raise ValueError("Table model database must be a simple identifier")
    return value


def _path_segment(value: object) -> str:
    encoded = base64.b32encode(str(value).encode("utf-8")).decode("ascii").rstrip("=")
    return f"s{encoded}"


def _ensure_schema(session, statement: str, exists_code: int) -> None:
    from iotdb.utils.exception import StatementExecutionException

    try:
        session.execute_non_query_statement(statement)
    except StatementExecutionException as exc:
        # 2.0.x can return metadata error 503 for an existing timeseries.
        expected_path = statement.split()[2]
        duplicate_path = f"503: Path [{expected_path}] already exist"
        if not (str(exc).startswith(f"{exists_code}:") or
                (exists_code == 506 and str(exc).rstrip('s.') == duplicate_path)):
            raise


class IoTDBUtil:
    """Persist waveform samples as timestamped IoTDB Tree measurements."""

    def __init__(
        self,
        host: str,
        port: int | str,
        user: str,
        password: str,
        database: str,
        *,
        model: str = "tree",
        table_name: str = "seismic_waveform",
        batch_size: int = 10_000,
        connection_timeout_ms: int = 30_000,
    ) -> None:
        if not host.strip():
            raise ValueError("IoTDB host cannot be empty")
        if batch_size < 1:
            raise ValueError("batch_size must be positive")
        if connection_timeout_ms < 1:
            raise ValueError("connection_timeout_ms must be positive")

        self.model = model.strip().lower()
        if self.model not in {"tree", "table"}:
            raise ValueError("model must be 'tree' or 'table'")
        if not _DATABASE_SEGMENT.fullmatch(table_name):
            raise ValueError("table_name must be a simple identifier")

        pool_config, pool_type, ts_data_type, tablet_type, column_type = _load_iotdb()
        self.database = (
            _database_path(database) if self.model == "tree" else _table_database_name(database)
        )
        self.table_name = table_name
        self.batch_size = batch_size
        self._double_type = ts_data_type.DOUBLE
        self._string_type = ts_data_type.STRING
        self._tablet_type = tablet_type
        self._column_type = column_type
        config = pool_config(
            host=host,
            port=str(port),
            user_name=user,
            password=password,
            connection_timeout_in_ms=connection_timeout_ms,
        )
        self.pool = pool_type(config, 1, connection_timeout_ms)
        self.pool.sql_dialect = self.model
        if self.model == "table":
            self.pool.database = self.database
        self._closed = False

        try:
            session = self.pool.get_session()
            try:
                _ensure_schema(session, f"CREATE DATABASE {self.database}", 501)
                if self.model == "table":
                    session.execute_non_query_statement(
                        f"CREATE TABLE IF NOT EXISTS {self.table_name} "
                        "(network STRING TAG, station STRING TAG, location STRING TAG, "
                        "channel STRING TAG, sample DOUBLE FIELD)"
                    )
            finally:
                self.pool.put_back(session)
        except Exception:
            self.close()
            raise

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> IoTDBUtil:
        """Build a connection from IOTDB_* environment variables."""
        env = os.environ if environ is None else environ
        return cls(
            host=env.get("IOTDB_HOST", "127.0.0.1"),
            port=env.get("IOTDB_PORT", "6667"),
            user=env.get("IOTDB_USER", "root"),
            password=env.get("IOTDB_PASSWORD", "root"),
            database=env.get("IOTDB_DATABASE", "iotdb_seismic"),
            model=env.get("DATA_MODEL", "tree"),
            table_name=env.get("TABLE_NAME", "seismic_waveform"),
            batch_size=int(env.get("IOTDB_BATCH_SIZE", "10000")),
            connection_timeout_ms=int(env.get("IOTDB_CONNECTION_TIMEOUT_MS", "30000")),
        )

    def insert_mseed_data(self, trace: Any) -> int:
        """Insert one ObsPy Trace and return the number of stored samples."""
        sample_count = len(trace.data)
        if sample_count == 0:
            return 0

        stats = trace.stats
        sampling_rate = float(stats.sampling_rate)
        if sampling_rate <= 0:
            raise ValueError("Trace sampling_rate must be positive")
        if sampling_rate > 1000:
            raise ValueError(
                "IoTDB millisecond timestamps cannot represent sampling rates above 1000 Hz"
            )

        device = ".".join(
            (
                self.database,
                "seismic",
                _path_segment(stats.network),
                _path_segment(stats.station),
                _path_segment(stats.location),
                _path_segment(stats.channel),
            )
        )
        start_ms = round(float(stats.starttime.timestamp) * 1000)
        session = self.pool.get_session()
        if self.model == "table":
            try:
                for offset in range(0, sample_count, self.batch_size):
                    end = min(offset + self.batch_size, sample_count)
                    timestamps = [
                        start_ms + round(index * 1000 / sampling_rate)
                        for index in range(offset, end)
                    ]
                    self._validate_timestamps(timestamps)
                    batch_data = trace.data[offset:end]
                    if hasattr(batch_data, "tolist"):
                        batch_data = batch_data.tolist()
                    values = [
                        [
                            str(stats.network),
                            str(stats.station),
                            str(stats.location),
                            str(stats.channel),
                            float(value),
                        ]
                        for value in batch_data
                    ]
                    tablet = self._tablet_type(
                        self.table_name,
                        ["network", "station", "location", "channel", "sample"],
                        [
                            self._string_type,
                            self._string_type,
                            self._string_type,
                            self._string_type,
                            self._double_type,
                        ],
                        values,
                        timestamps,
                        [self._column_type.TAG] * 4 + [self._column_type.FIELD],
                    )
                    session.insert_relational_tablet(tablet)
            finally:
                self.pool.put_back(session)
            return sample_count

        try:
            _ensure_schema(
                session, f"CREATE TIMESERIES {device}.sample "
                "WITH DATATYPE=DOUBLE, ENCODING=GORILLA", 506
            )
            for offset in range(0, sample_count, self.batch_size):
                end = min(offset + self.batch_size, sample_count)
                timestamps = [
                    start_ms + round(index * 1000 / sampling_rate)
                    for index in range(offset, end)
                ]
                self._validate_timestamps(timestamps)
                batch_data = trace.data[offset:end]
                if hasattr(batch_data, "tolist"):
                    batch_data = batch_data.tolist()
                values = [[float(value)] for value in batch_data]
                tablet = self._tablet_type(
                    device,
                    ["sample"],
                    [self._double_type],
                    values,
                    timestamps,
                )
                session.insert_tablet(tablet)
        finally:
            self.pool.put_back(session)
        return sample_count

    @staticmethod
    def _validate_timestamps(timestamps: list[int]) -> None:
        if any(timestamps[index] <= timestamps[index - 1] for index in range(1, len(timestamps))):
            raise ValueError("Trace sample timestamps collide at millisecond precision")

    def close(self) -> None:
        """Close the session pool; safe to call more than once."""
        if not self._closed:
            self._closed = True
            self.pool.close()

    def __enter__(self):
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()
