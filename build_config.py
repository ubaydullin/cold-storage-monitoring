"""Generate Telegraf and Grafana files for the simulator or XY-MD04 sensors."""

import argparse
import ipaddress
import json
import math
import re
from pathlib import Path
from urllib.parse import urlsplit

from simulator import CHAMBERS, CHANNELS, PORT, channel_id


DATASOURCE = {"type": "influxdb", "uid": "cold-influx"}
DEMO_BUCKET = "temperatures"
HARDWARE_BUCKET = "temperatures-hardware"
MILESIGHT_BUCKET = "temperatures-milesight"
QUERY = """from(bucket: BUCKET)
  |> range(start: START, stop: STOP)
  |> filter(fn: (r) => r._measurement == "cold_sensor" and FIELD_FILTER CHAMBER_FILTER)"""
HISTORY = QUERY.replace("START", "v.timeRangeStart").replace("STOP", "v.timeRangeStop")
TEMPERATURE = 'r._field == "temperature_c"'
QUALITY = 'r._field == "quality"'
EXPECTED = [(unit, channel_id(unit, channel))
            for unit in range(1, CHAMBERS + 1) for channel in range(CHANNELS)]
XY_MD04_REGISTER = 0x0001
XY_MD04_MIN_C = -40
XY_MD04_MAX_C = 120


def modbus_input(name: str, endpoint: str, *, hardware: bool) -> str:
    timeout = "700ms" if hardware else "1s"
    return f'''
[[inputs.modbus]]
  name = "{name}"
  controller = {json.dumps(endpoint)}
  transmission_mode = "TCP"
  timeout = "{timeout}"
  configuration_type = "metric"
  optimization = "max_insert"
  optimization_max_register_fill = 0
  tagexclude = ["name", "type", "slave_id"]
'''


def modbus_metric(slave_id: int, unit: int, sensor: str, fields: str) -> str:
    return f'''
  [[inputs.modbus.metric]]
    slave_id = {slave_id}
    byte_order = "ABCD"
    measurement = "cold_sensor"
    fields = [
{fields}
    ]
    [inputs.modbus.metric.tags]
      chamber = "C{unit:02d}"
      sensor = "{sensor}"
'''


def telegraf_config(gateways: tuple[str, ...] = ()) -> str:
    interval = "20s" if gateways else "10s"
    bucket = HARDWARE_BUCKET if gateways else DEMO_BUCKET
    result = f'''[agent]
  interval = "{interval}"
  flush_interval = "2s"
  omit_hostname = true
  skip_processors_after_aggregators = true
  metric_batch_size = 200
  metric_buffer_limit = 10000

'''
    if gateways:
        fields = (f'      {{register = "input", address = {XY_MD04_REGISTER}, '
                  'name = "temperature_c", type = "INT16", scale = 0.1},')
        # Sequential IDs match the labels across both buses, including during replacement.
        per_bus = len(EXPECTED) // len(gateways)
        for index, endpoint in enumerate(gateways):
            result += modbus_input(f"xy-md04-bus-{index + 1}", endpoint, hardware=True)
            start = index * per_bus
            for slave_id, (unit, sensor) in enumerate(EXPECTED[start:start + per_bus], start + 1):
                result += modbus_metric(slave_id, unit, sensor, fields)
        processing = f'''    temperature = metric.fields["temperature_c"]
    if temperature < {XY_MD04_MIN_C} or temperature > {XY_MD04_MAX_C}:
        metric.fields.pop("temperature_c")
        metric.fields["quality"] = 2
    else:
        metric.fields["quality"] = 0'''
    else:
        result += modbus_input("cold-simulator", f"tcp://127.0.0.1:{PORT}", hardware=False)
        for unit in range(1, CHAMBERS + 1):
            for channel in range(CHANNELS):
                fields = f'''\
      {{register = "input", address = {channel * 2}, name = "temperature_c", type = "INT16", scale = 0.01}},
      {{register = "input", address = {channel * 2 + 1}, name = "quality", type = "UINT16", output = "INT64"}},'''
                result += modbus_metric(unit, unit, channel_id(unit, channel), fields)
        processing = '''    if metric.fields["quality"] != 0:
        metric.fields.pop("temperature_c")'''
    return result + f'''
[[processors.starlark]]
  namepass = ["cold_sensor"]
  source = \'\'\'
def apply(metric):
{processing}
    return metric
\'\'\'

[[outputs.influxdb_v2]]
  urls = ["http://127.0.0.1:18086"]
  token = "${{COLD_INFLUX_WRITE_TOKEN}}"
  organization = "cold-storage"
  bucket = "{bucket}"
  timeout = "5s"
'''


def milesight_telegraf_config(broker: str) -> str:
    sensors = {sensor: f"C{unit:02d}" for unit, sensor in EXPECTED[:15]}
    return f'''[agent]
  interval = "10s"
  flush_interval = "2s"
  omit_hostname = true

[[inputs.mqtt_consumer]]
  servers = [{json.dumps(broker)}]
  topics = ["cold-storage/milesight/uplink"]
  qos = 1
  client_id = "cold-storage-telegraf"
  username = "${{COLD_MQTT_USERNAME}}"
  password = "${{COLD_MQTT_PASSWORD}}"
  data_format = "json"
  name_override = "milesight_uplink"
  json_string_fields = ["deviceName", "devEUI"]

[[processors.starlark]]
  namepass = ["milesight_uplink"]
  source = \'\'\'
SENSORS = {repr(sensors)}
def apply(metric):
    sensor = metric.fields.get("deviceName")
    if sensor not in SENSORS or not metric.fields.get("devEUI") or "temperature" not in metric.fields:
        return None
    value = metric.fields["temperature"]
    metric.name = "cold_sensor"
    metric.tags["sensor"] = sensor
    metric.tags["chamber"] = SENSORS[sensor]
    metric.tags["dev_eui"] = metric.fields.pop("devEUI")
    metric.fields.pop("deviceName")
    metric.fields.pop("temperature")
    if value < -30 or value > 60:
        metric.fields["quality"] = 2
    else:
        metric.fields["temperature_c"] = float(value)
        metric.fields["quality"] = 0
    return metric
\'\'\'

[[outputs.influxdb_v2]]
  urls = ["http://127.0.0.1:18086"]
  token = "${{COLD_INFLUX_WRITE_TOKEN}}"
  organization = "cold-storage"
  bucket = "{MILESIGHT_BUCKET}"
  timeout = "5s"
'''


def flux(template: str, field_filter: str, chamber: str = "", *, bucket: str = DEMO_BUCKET) -> str:
    chamber_filter = f'and r.chamber == "{chamber}"' if chamber else ""
    return (template.replace("BUCKET", json.dumps(bucket)).replace("FIELD_FILTER", field_filter)
            .replace("CHAMBER_FILTER", chamber_filter))


def panel(uid: int, title: str, kind: str, x: int, y: int, w: int, h: int,
          queries: list[str]) -> dict:
    return {
        "id": uid, "title": title, "type": kind, "datasource": DATASOURCE,
        "gridPos": {"x": x, "y": y, "w": w, "h": h},
        "targets": [{"datasource": DATASOURCE, "refId": chr(65 + index), "query": query}
                    for index, query in enumerate(queries)],
    }


def status_query(bucket: str = DEMO_BUCKET, inventory=EXPECTED, freshness_seconds: int = 40) -> str:
    rows = ",\n    ".join(
        f'{{chamber: "C{unit:02d}", sensor: "{sensor}", _time: time(v: 0), _value: -1}}'
        for unit, sensor in inventory
    )
    latest = flux(QUERY.replace("START", "-24h").replace("STOP", "now()"), QUALITY, bucket=bucket)
    return f'''import "array"
expected = array.from(rows: [
    {rows}
])
seen = {latest}
  |> last()
  |> keep(columns: ["chamber", "sensor", "_time", "_value"])
union(tables: [expected, seen])
  |> group(columns: ["chamber", "sensor"])
  |> sort(columns: ["_time"])
  |> last()
  |> map(fn: (r) => ({{
      chamber: r.chamber, sensor: r.sensor,
      last_seen: if r._value == -1 then "—" else string(v: r._time),
      state: if r._value == -1 then "No data for 24 hours"
        else if r._time < time(v: int(v: now()) - {freshness_seconds * 1000000000}) then "No recent data"
        else if r._value == 1 then "Sensor disconnected"
        else if r._value == 0 then "Online"
        else "Measurement error"
  }}))
  |> group()
  |> sort(columns: ["chamber", "sensor"])
'''


def dashboard(*, hardware: bool = False, milesight: bool = False, freshness_seconds: int = 40) -> dict:
    bucket = MILESIGHT_BUCKET if milesight else HARDWARE_BUCKET if hardware else DEMO_BUCKET
    inventory = EXPECTED[:15] if milesight else EXPECTED
    panels = [
        panel(1, "Connection and last measurement (UTC)", "table", 0, 0, 16, 13,
              [status_query(bucket, inventory, freshness_seconds)]),
        {"id": 2, "type": "alertlist", "title": "Refrigerator alerts" if hardware else "Demo alerts",
         "gridPos": {"x": 16, "y": 0, "w": 8, "h": 13},
         "options": {"alertName": "Cold Storage", "showInstances": True,
                     "stateFilter": {"firing": True, "pending": True, "error": True,
                                     "noData": True}}},
    ]
    for unit in range(1, CHAMBERS + 1):
        chamber = f"C{unit:02d}"
        history = flux(HISTORY, TEMPERATURE, chamber, bucket=bucket)
        recent = flux(QUERY.replace("START", f"-{freshness_seconds}s").replace("STOP", "now()"),
                      f"({TEMPERATURE} or {QUALITY})", chamber, bucket=bucket)
        y = 13 + (unit - 1) * 13
        current = panel(10 + unit, f"{chamber} · Current temperature", "stat",
                        0, y, 24, 4, [recent + '''
  |> toFloat()
  |> pivot(rowKey: ["_time"], columnKey: ["_field"], valueColumn: "_value")
  |> last(column: "quality")
  |> filter(fn: (r) => r.quality == 0.0 and exists r.temperature_c)
  |> keep(columns: ["_time", "sensor", "chamber", "temperature_c"])'''])
        current["fieldConfig"] = {
            "defaults": {"unit": "celsius", "decimals": 2, "displayName": "${__field.labels.sensor}"},
            "overrides": [],
        }
        trend = panel(20 + unit, f"{chamber} · Temperature history", "timeseries", 0, y + 4, 17, 9,
                      [history + "\n  |> aggregateWindow(every: v.windowPeriod, fn: mean, createEmpty: true)"])
        trend["fieldConfig"] = {
            "defaults": {"unit": "celsius", "spanNulls": False,
                         "displayName": "${__field.labels.sensor}"},
            "overrides": [],
        }
        trend["options"] = {"legend": {"displayMode": "list", "placement": "bottom"}}
        # Expose extrema on a dedicated table using the raw history.
        extrema = panel(30 + unit, f"{chamber} · Min and max in range", "table", 17, y + 4, 7, 9,
                        [f'''sample = {history}
lo = sample |> min() |> map(fn: (r) => ({{sensor: r.sensor, stat: "Min, °C", value: r._value}}))
hi = sample |> max() |> map(fn: (r) => ({{sensor: r.sensor, stat: "Max, °C", value: r._value}}))
union(tables: [lo, hi]) |> group() |> pivot(rowKey: ["sensor"], columnKey: ["stat"], valueColumn: "value")
  |> sort(columns: ["sensor"])'''])
        panels.extend((current, trend, extrema))
    return {
        "uid": "cold-storage", "title": "Cold Storage Monitoring", "schemaVersion": 39,
        "refresh": "10s", "time": {"from": "now-15m", "to": "now"},
        "panels": panels,
    }


def temperature_rule(unit: int, sensor: str, threshold: float, *, demo: bool,
                     bucket: str | None = None, freshness_seconds: int = 40) -> dict:
    bucket = bucket or (DEMO_BUCKET if demo else HARDWARE_BUCKET)
    query = flux(QUERY.replace("START", f"-{freshness_seconds}s").replace("STOP", "now()"),
                 TEMPERATURE, f"C{unit:02d}", bucket=bucket)
    query += f'\n  |> filter(fn: (r) => r.sensor == "{sensor}")'
    expression_ds = {"type": "__expr__", "uid": "__expr__"}
    return {
        # Keep the existing first channel's UID when switching profiles.
        "uid": "cold-demo-high" if sensor == "C01-S01" else f"cold-high-{sensor.lower()}",
        "title": f"Cold Storage {sensor} > {threshold} °C",
        "condition": "C", "for": "20s", "noDataState": "NoData",
        "execErrState": "Error",
        "labels": {"project": "cold-storage", "severity": "critical"},
        "annotations": {"summary": ("C01-S01 — demo temperature alert" if demo else
                                    f"{sensor} · Temperature above threshold")},
        "data": [
            {"refId": "A", "relativeTimeRange": {"from": freshness_seconds, "to": 0},
             "datasourceUid": "cold-influx",
             "model": {"refId": "A", "datasource": DATASOURCE, "query": query, "intervalMs": 10000}},
            {"refId": "B", "relativeTimeRange": {"from": 0, "to": 0},
             "datasourceUid": "__expr__",
             "model": {"refId": "B", "datasource": expression_ds, "type": "reduce",
                       "expression": "A", "reducer": "last"}},
            {"refId": "C", "relativeTimeRange": {"from": 0, "to": 0},
             "datasourceUid": "__expr__",
             "model": {"refId": "C", "datasource": expression_ds, "type": "math",
                       "expression": f"$B > {threshold}"}},
        ],
    }


def alert_rules(threshold: float | None = None, *, milesight: bool = False,
                freshness_seconds: int = 40) -> dict:
    if threshold is None:
        rules = [temperature_rule(1, "C01-S01", 8, demo=True)]
    else:
        inventory = EXPECTED[:15] if milesight else EXPECTED
        bucket = MILESIGHT_BUCKET if milesight else HARDWARE_BUCKET
        rules = [temperature_rule(unit, sensor, threshold, demo=False, bucket=bucket,
                                  freshness_seconds=freshness_seconds) for unit, sensor in inventory]
    provisioning = {"apiVersion": 1, "groups": [{
        "orgId": 1, "name": "cold-storage", "folder": "Cold Storage", "interval": "10s",
        "rules": rules,
    }]}
    if threshold is None:
        # Remove the extra hardware rules when switching back to the demo.
        provisioning["deleteRules"] = [{"orgId": 1, "uid": f"cold-high-{sensor.lower()}"}
                                       for _, sensor in EXPECTED[1:]]
    elif milesight:
        provisioning["deleteRules"] = [{"orgId": 1, "uid": f"cold-high-{sensor.lower()}"}
                                       for _, sensor in EXPECTED[15:]]
    return provisioning


def gateway_endpoint(value: str, *, mqtt: bool = False) -> str:
    try:
        url = urlsplit(value)
        if (url.scheme not in (("tcp", "ssl") if mqtt else ("tcp",)) or not url.hostname or not url.port or url.username is not None
                or url.path or url.query or url.fragment):
            raise ValueError
        host = url.hostname
        if ":" in host:
            host = f"[{ipaddress.IPv6Address(host)}]"
        elif not re.fullmatch(r"[a-z0-9][a-z0-9.-]*", host):
            raise ValueError
        return f"{url.scheme}://{host}:{url.port}"
    except ValueError:
        raise argparse.ArgumentTypeError("укажите адрес в формате tcp://HOST:PORT") from None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--profile", choices=("simulator", "xy-md04", "milesight"), default="simulator")
    parser.add_argument("--gateway", type=gateway_endpoint, action="append", default=[],
                        help="адрес Modbus TCP, по одному на каждый канал RS-485")
    parser.add_argument("--high-threshold", type=float, metavar="CELSIUS",
                        help="верхний порог для всех 24 датчиков XY-MD04")
    parser.add_argument("--mqtt-broker", type=lambda value: gateway_endpoint(value, mqtt=True),
                        help="адрес MQTT-брокера tcp://HOST:PORT или ssl://HOST:PORT")
    parser.add_argument("--freshness-seconds", type=int, default=1800,
                        help="срок актуальности показания Milesight, по умолчанию 1800 секунд")
    args = parser.parse_args()
    hardware = args.profile == "xy-md04"
    milesight = args.profile == "milesight"
    if hardware:
        if len(args.gateway) not in (1, 2) or len(set(args.gateway)) != len(args.gateway):
            parser.error("для xy-md04 задайте один или два разных адреса --gateway")
        threshold = args.high_threshold
        if threshold is None or not math.isfinite(threshold) or not XY_MD04_MIN_C <= threshold < XY_MD04_MAX_C:
            parser.error("для xy-md04 задайте --high-threshold в диапазоне от −40 до менее 120 °C")
    elif milesight:
        if args.gateway or not args.mqtt_broker:
            parser.error("для milesight задайте --mqtt-broker без --gateway")
        if (args.high_threshold is None or not math.isfinite(args.high_threshold)
                or not -30 <= args.high_threshold < 60 or args.freshness_seconds < 30):
            parser.error("задайте --high-threshold от −30 до менее 60 °C и --freshness-seconds от 30")
    elif args.gateway or args.high_threshold is not None or args.mqtt_broker:
        parser.error("--gateway и --high-threshold используются с --profile xy-md04")
    output = args.directory
    output.mkdir(parents=True, exist_ok=True)
    config = milesight_telegraf_config(args.mqtt_broker) if milesight else telegraf_config(tuple(args.gateway))
    (output / "telegraf.conf").write_text(config, encoding="utf-8")
    freshness = args.freshness_seconds if milesight else 40
    for name, data in (("dashboard.json", dashboard(hardware=hardware, milesight=milesight, freshness_seconds=freshness)),
                       ("alerts.json", alert_rules(args.high_threshold, milesight=milesight, freshness_seconds=freshness))):
        (output / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                                   encoding="utf-8")


if __name__ == "__main__":
    main()
