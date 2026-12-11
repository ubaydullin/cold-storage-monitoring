"""Read-only Modbus TCP simulator for the cold storage test bench."""

import argparse
import asyncio
import logging
import math
import struct
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path


CHAMBERS = 4
CHANNELS = 6
PORT = 15020
LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Reading:
    centidegrees: int
    quality: int = 0


def channel_id(unit: int, channel: int) -> str:
    return f"C{unit:02d}-S{channel + 1:02d}"


def readings(unit: int, elapsed: float, scenario: str) -> list[Reading] | None:
    phase = elapsed % 420
    # One silent unit, then a short outage affecting the entire virtual gateway.
    if scenario == "demo" and (
        (unit == 3 and 230 <= phase < 290) or 310 <= phase < 370
    ):
        return None

    door_heat = 0.0
    if scenario == "demo" and unit == 1:
        if 30 <= phase < 60:
            door_heat = (phase - 30) / 30 * 6.5
        elif 60 <= phase < 130:
            door_heat = 6.5
        elif 130 <= phase < 190:
            door_heat = (190 - phase) / 60 * 6.5

    sample = []
    for channel in range(CHANNELS):
        if scenario == "demo" and unit == 2 and channel == 0 and 90 <= phase < 160:
            sample.append(Reading(0, quality=1))
            continue
        base = 2.7 + unit * 0.25 + channel * 0.09
        drift = 0.20 * math.sin(elapsed / 31 + unit + channel / 3)
        noise = 0.04 * math.sin(elapsed * 1.9 + channel)
        sample.append(Reading(round((base + drift + noise + door_heat) * 100)))
    return sample


def reply(unit: int, pdu: bytes, elapsed: float, scenario: str) -> bytes | None:
    function = pdu[0]
    if not 1 <= unit <= CHAMBERS:
        return bytes((function | 0x80, 0x0B))
    if function != 4:
        return bytes((function | 0x80, 1))
    if len(pdu) != 5:
        return bytes((0x84, 3))
    address, count = struct.unpack(">HH", pdu[1:])
    if not 1 <= count <= 125:
        return bytes((0x84, 3))
    if address + count > CHANNELS * 2:
        return bytes((0x84, 2))

    sample = readings(unit, elapsed, scenario)
    if sample is None:
        return None
    registers = [
        register
        for reading in sample
        for register in (reading.centidegrees & 0xFFFF, reading.quality)
    ]
    values = registers[address : address + count]
    return bytes((4, count * 2)) + struct.pack(f">{count}H", *values)


def xy_md04_reply(unit: int, pdu: bytes, elapsed: float,
                  device_ids: range, heat_file: Path | None = None) -> bytes:
    function = pdu[0]
    if unit not in device_ids:
        return bytes((function | 0x80, 0x0B))
    if function != 4:
        return bytes((function | 0x80, 1))
    if len(pdu) != 5:
        return b"\x84\x03"
    address, count = struct.unpack(">HH", pdu[1:])
    if not 1 <= count <= 125:
        return b"\x84\x03"
    if address < 1 or address + count > 3:
        return b"\x84\x02"
    chamber, channel = divmod(unit - 1, CHANNELS)
    sample = readings(chamber + 1, elapsed, "normal")
    temperature = round(sample[channel].centidegrees / 10)
    if unit == 1 and heat_file is not None and heat_file.exists():
        temperature += 65
    registers = (temperature, 650)  # Tenths of a degree and tenths of % RH.
    values = registers[address - 1:address - 1 + count]
    return bytes((4, count * 2)) + struct.pack(f">{count}h", *values)


def client_handler(
    scenario: str, started: float, *,
    responder: Callable[[int, bytes, float], bytes | None] | None = None,
) -> Callable[[asyncio.StreamReader, asyncio.StreamWriter], Awaitable[None]]:
    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            while True:
                header = await asyncio.wait_for(reader.readexactly(7), timeout=60)
                transaction, protocol, length, unit = struct.unpack(">HHHB", header)
                if protocol != 0 or not 2 <= length <= 254:
                    return
                pdu = await asyncio.wait_for(reader.readexactly(length - 1), timeout=5)
                elapsed = time.monotonic() - started
                response = reply(unit, pdu, elapsed, scenario) if responder is None else responder(unit, pdu, elapsed)
                if response is None:
                    # Leave the request unanswered so the collector sees a timeout.
                    continue
                writer.write(
                    struct.pack(">HHHB", transaction, 0, len(response) + 1, unit)
                    + response
                )
                await asyncio.wait_for(writer.drain(), timeout=5)
        except (asyncio.IncompleteReadError, ConnectionError, TimeoutError):
            pass
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except ConnectionError:
                pass

    return handle


async def serve(port: int, scenario: str, device_ids: range | None = None,
                heat_file: Path | None = None) -> None:
    def respond(unit: int, pdu: bytes, elapsed: float) -> bytes:
        return xy_md04_reply(unit, pdu, elapsed, device_ids, heat_file)

    server = await asyncio.start_server(
        client_handler(scenario, time.monotonic(), responder=respond if device_ids is not None else None),
        host="127.0.0.1", port=port,
    )
    LOG.info("Modbus TCP 127.0.0.1:%s, scenario=%s", port, scenario)
    async with server:
        await server.serve_forever()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=PORT, choices=range(1, 65536),
                        metavar="PORT")
    parser.add_argument("--scenario", choices=("normal", "demo"), default="normal")
    parser.add_argument("--xy-md04-bus", type=int, choices=(1, 2),
                        help="эмуляция шлюза, адреса 1–12 на первой линии и 13–24 на второй")
    parser.add_argument("--heat-file", type=Path,
                        help="пока файл существует, датчик с адресом 1 показывает нагрев")
    args = parser.parse_args()
    device_ids = None
    if args.xy_md04_bus is not None:
        if args.scenario != "normal":
            parser.error("для режима XY-MD04 используйте --heat-file")
        per_bus = CHAMBERS * CHANNELS // 2
        first_id = (args.xy_md04_bus - 1) * per_bus + 1
        device_ids = range(first_id, first_id + per_bus)
    elif args.heat_file is not None:
        parser.error("--heat-file требует --xy-md04-bus")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        asyncio.run(serve(args.port, args.scenario, device_ids, args.heat_file))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
