#!/usr/bin/env python3
"""Local test relay to the P0 broker tunnel. Inject connection or publisher ACK loss."""
import asyncio
import json
from pathlib import Path
import struct
import sys
import time

MODE = Path(sys.argv[1])
LOG = Path(sys.argv[2])


def mode():
    return MODE.read_text().strip()


async def to_broker(reader, writer):
    while chunk := await reader.read(65536):
        writer.write(chunk)
        await writer.drain()


async def to_app(reader, writer):
    while True:
        header = await reader.readexactly(7)
        kind, channel, length = struct.unpack(">BHI", header)
        body = await reader.readexactly(length + 1)
        is_confirm = kind == 1 and body[:4] == b"\x00\x3c\x00\x50"
        if is_confirm and mode() == "drop-confirm":
            with LOG.open("a") as output:
                output.write(json.dumps({"atUnixMs": time.time_ns() // 1_000_000, "channel": channel,
                                         "action": "dropped-publisher-ack"}) + "\n")
            continue
        writer.write(header + body)
        await writer.drain()


async def wait_for_disconnect():
    while mode() != "down":
        await asyncio.sleep(.05)


async def client(reader, writer):
    broker = None
    try:
        if mode() == "down":
            return
        broker_reader, broker = await asyncio.open_connection("127.0.0.1", 35672)
        tasks = [asyncio.create_task(task) for task in
                 (to_broker(reader, broker), to_app(broker_reader, writer), wait_for_disconnect())]
        _, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    except OSError:
        pass
    finally:
        writer.close()
        if broker:
            broker.close()


async def main():
    server = await asyncio.start_server(client, "127.0.0.1", 35673)
    async with server:
        await server.serve_forever()


asyncio.run(main())
