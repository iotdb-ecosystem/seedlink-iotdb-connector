"""Receive SeedLink waveform data and write it to Apache IoTDB."""

from __future__ import annotations

import logging
import os
from collections.abc import Iterable
from typing import Any

from obspy.clients.seedlink.easyseedlink import EasySeedLinkClient

from iotdbUtil import IoTDBUtil
from seedlink_config import configured_streams

LOGGER = logging.getLogger(__name__)


class MySeedlinkClient(EasySeedLinkClient):
    def __init__(self, seedlinkserver: str, sink: IoTDBUtil) -> None:
        super().__init__(seedlinkserver)
        self.iotdb = sink

    def on_data(self, trace: Any) -> None:
        sample_count = self.iotdb.insert_mseed_data(trace)
        LOGGER.info("Stored %d samples from %s", sample_count, trace.id)


def _select_streams(client: MySeedlinkClient, streams: Iterable[tuple[str, str, str]]) -> None:
    for network, station, channel in streams:
        client.select_stream(network, station, channel)


def main() -> None:
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(message)s",
    )
    server = os.environ.get("SEEDLINK_SERVER", "rtserve.iris.washington.edu:18000")
    sink = IoTDBUtil.from_env()
    try:
        client = MySeedlinkClient(server, sink)
        _select_streams(client, configured_streams())
        client.run()
    finally:
        sink.close()


if __name__ == "__main__":
    main()
