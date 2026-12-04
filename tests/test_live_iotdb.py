import os
import unittest
import uuid
from types import SimpleNamespace

from iotdbUtil import IoTDBUtil, _path_segment


@unittest.skipUnless(os.getenv('IOTDB_TEST_PORT'), 'requires an isolated Tree RPC endpoint')
class TestLiveWaveforms(unittest.TestCase):
    def test_batch_and_replay(self):
        name = 'root.wave_' + uuid.uuid4().hex
        with IoTDBUtil('127.0.0.1', os.environ['IOTDB_TEST_PORT'], os.environ['IOTDB_TEST_USER'],
                       os.environ['IOTDB_TEST_PASSWORD'], name, batch_size=2) as util:
            stats = SimpleNamespace(network='IU', station='ANMO', location='00', channel='BHZ',
                                    starttime=SimpleNamespace(timestamp=1700000000.0), sampling_rate=2)
            trace = SimpleNamespace(stats=stats, data=[1.0, -2.5, 3.0])
            try:
                for _ in range(2):
                    self.assertEqual(util.insert_mseed_data(trace), 3)
                path = name + '.seismic.' + '.'.join(map(_path_segment, ('IU', 'ANMO', '00', 'BHZ')))
                session = util.pool.get_session()
                try:
                    with session.execute_query_statement('SELECT sample FROM ' + path + ' LIMIT 4') as result:
                        frame = result.todf()
                    self.assertEqual(frame.iloc[:, -1].tolist(), trace.data)
                    self.assertEqual(frame.iloc[:, 0].tolist(), [1700000000000, 1700000000500, 1700000001000])
                finally:
                    util.pool.put_back(session)
            finally:
                session = util.pool.get_session()
                try:
                    session.execute_non_query_statement('DROP DATABASE ' + name)
                finally:
                    util.pool.put_back(session)


@unittest.skipUnless(os.getenv('IOTDB_TEST_TABLE_PORT'), 'requires an isolated table RPC endpoint')
class TestLiveTableWaveforms(unittest.TestCase):
    def test_batch_and_replay(self):
        database = 'wave_' + uuid.uuid4().hex
        table = 'waveform_' + uuid.uuid4().hex
        with IoTDBUtil('127.0.0.1', os.environ['IOTDB_TEST_TABLE_PORT'],
                       os.environ['IOTDB_TEST_TABLE_USER'], os.environ['IOTDB_TEST_TABLE_PASSWORD'],
                       database, model='table', table_name=table, batch_size=2) as util:
            stats = SimpleNamespace(network='IU', station='ANMO', location='00', channel='BHZ',
                                    starttime=SimpleNamespace(timestamp=1700000000.0), sampling_rate=2)
            trace = SimpleNamespace(stats=stats, data=[1.0, -2.5, 3.0])
            try:
                for _ in range(2):
                    self.assertEqual(util.insert_mseed_data(trace), 3)
                session = util.pool.get_session()
                try:
                    with session.execute_query_statement(
                            f'SELECT time, sample FROM {table} LIMIT 4') as result:
                        frame = result.todf()
                    self.assertEqual(frame.iloc[:, -1].tolist(), trace.data)
                    self.assertEqual(frame.iloc[:, 0].tolist(),
                                     [1700000000000, 1700000000500, 1700000001000])
                finally:
                    util.pool.put_back(session)
            finally:
                session = util.pool.get_session()
                try:
                    session.execute_non_query_statement('DROP DATABASE ' + database)
                finally:
                    util.pool.put_back(session)
