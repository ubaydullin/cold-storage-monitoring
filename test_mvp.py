import asyncio
import os
import struct
import tempfile
import time
import tomllib
import unittest
from pathlib import Path

from build_config import alert_rules, dashboard, telegraf_config, milesight_telegraf_config, gateway_endpoint
from simulator import channel_id, client_handler, readings, reply


class SimulatorTests(unittest.TestCase):
    def test_demo(self) -> None:
        self.assertTrue(all(reading.centidegrees < 800 for reading in readings(1, 0, "demo")))
        self.assertTrue(all(reading.centidegrees > 800 for reading in readings(1, 80, "demo")))
        self.assertEqual(readings(2, 100, "demo")[0].quality, 1)
        self.assertEqual(readings(2, 100, "demo")[1].quality, 0)
        self.assertTrue(all(reading.centidegrees < 800 for reading in readings(1, 200, "demo")))
        self.assertIsNone(readings(3, 240, "demo"))
        self.assertIsNotNone(readings(4, 240, "demo"))
        self.assertTrue(all(readings(unit, 330, "demo") is None for unit in range(1, 5)))
        self.assertTrue(all(readings(unit, 380, "demo") is not None for unit in range(1, 5)))

    def test_exceptions_and_wire_values(self) -> None:
        self.assertEqual(reply(1, bytes.fromhex("0600000001"), 0, "normal"), b"\x86\x01")
        self.assertEqual(reply(1, bytes.fromhex("04000b0002"), 0, "normal"), b"\x84\x02")
        self.assertEqual(reply(1, bytes.fromhex("0400000000"), 0, "normal"), b"\x84\x03")
        self.assertEqual(reply(5, bytes.fromhex("040000000c"), 0, "normal"), b"\x84\x0b")
        fault = reply(2, bytes.fromhex("0400000002"), 100, "demo")
        self.assertEqual(fault, b"\x04\x04\x00\x00\x00\x01")


class CollectorContractTests(unittest.IsolatedAsyncioTestCase):
    def test_milesight_contract(self) -> None:
        config = tomllib.loads(milesight_telegraf_config("ssl://broker.example:8883"))
        source = config["inputs"]["mqtt_consumer"][0]
        self.assertEqual(source["servers"], ["ssl://broker.example:8883"])
        self.assertEqual(source["topics"], ["cold-storage/milesight/uplink"])
        self.assertEqual(config["outputs"]["influxdb_v2"][0]["bucket"], "temperatures-milesight")
        self.assertEqual(gateway_endpoint("ssl://broker.example:8883", mqtt=True), "ssl://broker.example:8883")
        board = dashboard(milesight=True, freshness_seconds=1800)
        status = board["panels"][0]["targets"][0]["query"]
        self.assertIn("C03-S03", status)
        self.assertNotIn("C03-S04", status)
        self.assertIn("1800000000000", status)
        rules = alert_rules(8, milesight=True, freshness_seconds=1800)
        self.assertEqual(len(rules["groups"][0]["rules"]), 15)
        self.assertEqual(len(rules["deleteRules"]), 9)
        for rule in rules["groups"][0]["rules"]:
            self.assertIn('bucket: "temperatures-milesight"', rule["data"][0]["model"]["query"])
            self.assertEqual(rule["data"][0]["relativeTimeRange"]["from"], 1800)

    async def test_telegraf_layout_against_modbus_server(self) -> None:
        config = tomllib.loads(telegraf_config())
        self.assertEqual(config["agent"]["interval"], "10s")
        metrics = config["inputs"]["modbus"][0]["metric"]
        self.assertEqual(len(metrics), 24)
        server = await asyncio.start_server(
            client_handler("normal", time.monotonic()), host="127.0.0.1", port=0
        )
        async with server:
            port = server.sockets[0].getsockname()[1]
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            try:
                observed = set()
                for unit in range(1, 5):
                    # The Telegraf optimizer can combine adjacent fields into one FC04 read.
                    writer.write(struct.pack(">HHHBBHH", unit + 20, 0, 6, unit, 4, 0, 12))
                    await writer.drain()
                    header = await asyncio.wait_for(reader.readexactly(7), timeout=2)
                    transaction, protocol, length, reply_unit = struct.unpack(">HHHB", header)
                    self.assertEqual((transaction, protocol, length, reply_unit), (unit + 20, 0, 27, unit))
                    pdu = await asyncio.wait_for(reader.readexactly(length - 1), timeout=2)
                    self.assertEqual(pdu[:2], b"\x04\x18")
                    for metric in (metric for metric in metrics if metric["slave_id"] == unit):
                        temp, status = metric["fields"]
                        channel = temp["address"] // 2
                        sensor = metric["tags"]["sensor"]
                        self.assertEqual(sensor, channel_id(unit, channel))
                        observed.add(sensor)
                        self.assertEqual(metric["measurement"], "cold_sensor")
                        self.assertEqual(temp["register"], "input")
                        self.assertEqual(status["address"], temp["address"] + 1)
                        value = struct.unpack_from(">h", pdu, 2 + temp["address"] * 2)[0]
                        quality = struct.unpack_from(">H", pdu, 2 + status["address"] * 2)[0]
                        self.assertGreater(value * temp["scale"], 0)
                        self.assertLess(value * temp["scale"], 8)
                        self.assertEqual(quality, 0)
                self.assertEqual(len(observed), 24)
            finally:
                writer.close()
                await writer.wait_closed()

    def test_dashboard_and_rule_reference_the_same_inventory(self) -> None:
        panels = dashboard()["panels"]
        self.assertEqual(len(panels), 14)
        self.assertEqual(len({p["id"] for p in panels}), len(panels))
        query = panels[0]["targets"][0]["query"]
        for unit in range(1, 5):
            for channel in range(6):
                self.assertIn(channel_id(unit, channel), query)
        rule = alert_rules()["groups"][0]["rules"][0]
        self.assertIn("C01-S01", rule["data"][0]["model"]["query"])
        self.assertEqual(rule["data"][-1]["model"]["expression"], "$B > 8")

    @unittest.skipUnless(os.environ.get("COLD_TEST_TELEGRAF"), "COLD_TEST_TELEGRAF not set")
    async def test_real_telegraf_output(self) -> None:
        executable = os.environ["COLD_TEST_TELEGRAF"]
        env = {**os.environ, "COLD_INFLUX_WRITE_TOKEN": "test-only"}
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "telegraf.conf"
            for phase, count in ((0, 24), (100, 24), (240, 18), (330, 0)):
                with self.subTest(phase=phase):
                    server = await asyncio.start_server(
                        client_handler("demo", time.monotonic() - phase),
                        host="127.0.0.1", port=0,
                    )
                    async with server:
                        port = server.sockets[0].getsockname()[1]
                        config.write_text(
                            telegraf_config().replace("127.0.0.1:15020", f"127.0.0.1:{port}"),
                            encoding="utf-8",
                        )
                        process = await asyncio.create_subprocess_exec(
                            executable, "--config", str(config), "--test",
                            env=env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                        )
                        try:
                            output, errors = await asyncio.wait_for(process.communicate(), timeout=15)
                        finally:
                            if process.returncode is None:
                                process.kill()
                                await process.wait()
                    logs = (output + errors).decode(errors="replace")
                    lines = [line for line in logs.splitlines() if line.startswith("> cold_sensor,")]
                    self.assertEqual(len(lines), count, logs)
                    if phase == 0:
                        self.assertTrue(all("quality=0i,temperature_c=" in line for line in lines), logs)
                    if phase == 100:
                        fault = [line for line in lines if "sensor=C02-S01 " in line]
                        self.assertEqual(len(fault), 1, logs)
                        self.assertIn(" quality=1i ", fault[0])
                        self.assertNotIn("temperature_c=", fault[0])
                    if phase == 240:
                        self.assertFalse(any("chamber=C03" in line for line in lines), logs)
                    if phase == 330:
                        self.assertIn("timeout", logs.lower(), logs)
