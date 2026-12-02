# SeedLink to IoTDB Writer

A Python application that reads seismic waveform data from IRIS, decodes the
samples with ObsPy, and writes timestamped measurements to Apache IoTDB.

## Install

This integration requires Python 3.8 or newer and the Tree data model. Install
its dependencies with:

```sh
python -m pip install -r requirements-iotdb.txt
```

## Configure and run

Configure the IoTDB connection and selected waveform streams with environment
variables, then start the writer:

```powershell
$env:IOTDB_HOST = "127.0.0.1"
$env:IOTDB_PORT = "6667"
$env:IOTDB_USER = "root"
$env:IOTDB_PASSWORD = "root"
$env:IOTDB_DATABASE = "seismic"
$env:SEEDLINK_STREAMS = "IU.ANMO.BHZ,IU.ADK.BHZ"
python seedlink2iotdb.py
```

The client creates the database and `DOUBLE` `sample` measurement as needed,
then writes samples in batches. Database names may be supplied as a plain name
or a full Tree path such as `root.seismic`. Stream identifiers use the
`NET.STA.CHA` format; when omitted, two default streams are used. Set
`SEEDLINK_SERVER` to select another SeedLink endpoint.

Sample paths are stored below the configured database, under a `seismic` device
hierarchy. Network, station, location, and channel components are encoded to
keep the path segments distinct and valid. Timestamps are written in
milliseconds, so the server must use millisecond timestamp precision and sample
rates must not exceed 1000 Hz. `IOTDB_BATCH_SIZE` controls samples per batch;
`IOTDB_CONNECTION_TIMEOUT_MS` controls connection timeout.

## Tests

Offline adapter tests use a mock session pool and require no running database or
SeedLink stream:

```sh
python -m unittest discover -s tests -v
```
