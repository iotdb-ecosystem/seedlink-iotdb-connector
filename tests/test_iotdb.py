from __future__ import annotations

import base64
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import iotdbUtil
from iotdbUtil import IoTDBUtil
from seedlink_config import configured_streams


class FakeTablet:
    def __init__(self, device, measurements, data_types, values, timestamps, column_types=None):
        self.device = device
        self.measurements = measurements
        self.data_types = data_types
        self.values = values
        self.timestamps = timestamps
        self.column_types = column_types


class FakeSession:
    def __init__(self):
        self.statements = []
        self.tablets = []
        self.relational_tablets = []

    def execute_non_query_statement(self, statement):
        self.statements.append(statement)

    def insert_tablet(self, tablet):
        self.tablets.append(tablet)

    def insert_relational_tablet(self, tablet):
        self.relational_tablets.append(tablet)


class FakePool:
    def __init__(self, config, pool_size, wait_timeout_ms):
        self.config = config
        self.pool_size = pool_size
        self.wait_timeout_ms = wait_timeout_ms
        self.session = FakeSession()
        self.closed = False
        self.returned = []

    def get_session(self):
        return self.session

    def put_back(self, session):
        self.returned.append(session)

    def close(self):
        self.closed = True


class FakePoolConfig:
    def __init__(self, **values):
        self.values = values


class IoTDBUtilTests(unittest.TestCase):
    def setUp(self):
        self.pools = []

        def make_pool(config, pool_size, timeout):
            pool = FakePool(config, pool_size, timeout)
            self.pools.append(pool)
            return pool

        self.load_patcher = patch.object(
            iotdbUtil,
            "_load_iotdb",
            return_value=(
                FakePoolConfig,
                make_pool,
                SimpleNamespace(DOUBLE="DOUBLE", STRING="STRING"),
                FakeTablet,
                SimpleNamespace(TAG="TAG", FIELD="FIELD"),
            ),
        )
        self.load_patcher.start()
        self.addCleanup(self.load_patcher.stop)

    def _util(self, **overrides):
        values = {
            "host": "localhost",
            "port": 6667,
            "user": "root",
            "password": "root",
            "database": "iotdb_test_seismic",
            "batch_size": 10,
        }
        values.update(overrides)
        return IoTDBUtil(**values)

    def test_creates_tree_database_and_configures_pool(self):
        util = self._util(database="root.iotdb_test_seismic")
        pool = self.pools[0]

        self.assertEqual("root.iotdb_test_seismic", util.database)
        self.assertEqual("tree", pool.sql_dialect)
        self.assertEqual(
            "CREATE DATABASE root.iotdb_test_seismic",
            pool.session.statements[0],
        )
        self.assertEqual("localhost", pool.config.values["host"])
        self.assertEqual("6667", pool.config.values["port"])
        self.assertEqual([pool.session], pool.returned)

    def test_rejects_invalid_database_path(self):
        with self.assertRaisesRegex(ValueError, "valid Tree path"):
            self._util(database="root.iotdb_test_seismic; DROP DATABASE root.iotdb_test_other")

    def test_writes_samples_as_double_tree_tablets(self):
        util = self._util()
        starttime = SimpleNamespace(timestamp=1_700_000_000.123)
        trace = SimpleNamespace(
            id="IU.ANMO.00.BHZ",
            stats=SimpleNamespace(
                network="IU",
                station="ANMO",
                location="00",
                channel="BHZ",
                starttime=starttime,
                sampling_rate=2.0,
            ),
            data=[1, -2.5, 3],
        )

        count = util.insert_mseed_data(trace)
        tablet = self.pools[0].session.tablets[0]
        encode = lambda value: "s" + base64.b32encode(value.encode()).decode().rstrip("=")

        self.assertEqual(3, count)
        self.assertEqual(
            ".".join(("root.iotdb_test_seismic", "seismic", encode("IU"), encode("ANMO"), encode("00"), encode("BHZ"))),
            tablet.device,
        )
        self.assertEqual(["sample"], tablet.measurements)
        self.assertEqual(["DOUBLE"], tablet.data_types)
        self.assertEqual([[1.0], [-2.5], [3.0]], tablet.values)
        self.assertEqual([1_700_000_000_123, 1_700_000_000_623, 1_700_000_001_123], tablet.timestamps)
        self.assertIn(
            f"CREATE TIMESERIES {tablet.device}.sample "
            "WITH DATATYPE=DOUBLE, ENCODING=GORILLA",
            self.pools[0].session.statements,
        )

    def test_splits_large_trace_into_configured_batches(self):
        util = self._util(batch_size=2)
        trace = SimpleNamespace(
            stats=SimpleNamespace(
                network="IU",
                station="ANMO",
                location="",
                channel="BHZ",
                starttime=SimpleNamespace(timestamp=100.0),
                sampling_rate=4.0,
            ),
            data=[0, 1, 2, 3, 4],
        )

        self.assertEqual(5, util.insert_mseed_data(trace))
        tablets = self.pools[0].session.tablets
        self.assertEqual([2, 2, 1], [len(tablet.values) for tablet in tablets])
        self.assertEqual([100_000, 100_250, 100_500, 100_750, 101_000], [
            timestamp for tablet in tablets for timestamp in tablet.timestamps
        ])

    def test_writes_table_rows_with_stream_identifiers_as_tags(self):
        util = self._util(database="root.iotdb_test_seismic", model="table", batch_size=2)
        pool = self.pools[0]
        trace = SimpleNamespace(
            stats=SimpleNamespace(
                network="IU",
                station="ANMO",
                location="00",
                channel="BHZ",
                starttime=SimpleNamespace(timestamp=1_700_000_000.123),
                sampling_rate=2.0,
            ),
            data=[1, -2.5, 3],
        )

        count = util.insert_mseed_data(trace)

        self.assertEqual("table", pool.sql_dialect)
        self.assertEqual("iotdb_test_seismic", pool.database)
        self.assertEqual("CREATE DATABASE iotdb_test_seismic", pool.session.statements[0])
        self.assertIn(
            "CREATE TABLE IF NOT EXISTS seismic_waveform "
            "(network STRING TAG, station STRING TAG, location STRING TAG, "
            "channel STRING TAG, sample DOUBLE FIELD)",
            pool.session.statements,
        )
        tablets = pool.session.relational_tablets
        self.assertEqual(3, count)
        self.assertEqual([2, 1], [len(tablet.values) for tablet in tablets])
        self.assertEqual("seismic_waveform", tablets[0].device)
        self.assertEqual(
            ["network", "station", "location", "channel", "sample"],
            tablets[0].measurements,
        )
        self.assertEqual(
            ["STRING", "STRING", "STRING", "STRING", "DOUBLE"],
            tablets[0].data_types,
        )
        self.assertEqual(["TAG", "TAG", "TAG", "TAG", "FIELD"], tablets[0].column_types)
        self.assertEqual(
            [["IU", "ANMO", "00", "BHZ", 1.0], ["IU", "ANMO", "00", "BHZ", -2.5]],
            tablets[0].values,
        )
        self.assertEqual(
            [1_700_000_000_123, 1_700_000_000_623, 1_700_000_001_123],
            [timestamp for tablet in tablets for timestamp in tablet.timestamps],
        )
        self.assertEqual([pool.session, pool.session], pool.returned)

    def test_rejects_invalid_table_names_and_model(self):
        with self.assertRaisesRegex(ValueError, "simple identifier"):
            self._util(model="table", table_name="waveform; DROP TABLE other")
        with self.assertRaisesRegex(ValueError, "simple identifier"):
            self._util(model="table", database="root.one.two")
        with self.assertRaisesRegex(ValueError, "model must be"):
            self._util(model="unknown")

    def test_rejects_sample_rates_that_cannot_fit_millisecond_precision(self):
        util = self._util()
        trace = SimpleNamespace(
            stats=SimpleNamespace(sampling_rate=2000),
            data=[1],
        )
        with self.assertRaisesRegex(ValueError, "above 1000 Hz"):
            util.insert_mseed_data(trace)

    def test_empty_trace_is_a_noop(self):
        util = self._util()
        trace = SimpleNamespace(data=[], stats=SimpleNamespace())

        self.assertEqual(0, util.insert_mseed_data(trace))
        self.assertEqual([], self.pools[0].session.tablets)

    def test_close_is_idempotent(self):
        util = self._util()
        pool = self.pools[0]

        util.close()
        util.close()

        self.assertTrue(pool.closed)


class SeedLinkConfigTests(unittest.TestCase):
    def test_default_streams_match_existing_configuration(self):
        self.assertEqual(
            (("IU", "ANMO", "BHZ"), ("IU", "ADK", "BHZ")),
            configured_streams(""),
        )

    def test_parses_custom_streams(self):
        self.assertEqual(
            (("IU", "ANMO", "BHZ"), ("US", "ABC", "HHZ")),
            configured_streams("IU.ANMO.BHZ, US.ABC.HHZ"),
        )

    def test_rejects_malformed_streams(self):
        with self.assertRaisesRegex(ValueError, "NET.STA.CHA"):
            configured_streams("IU.ANMO")


if __name__ == "__main__":
    unittest.main()
