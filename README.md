# Cold Storage Monitoring

Capstone prototype for temperature monitoring in refrigerated storage using a simulated Milesight EM320-TH sensor network and the Grafana stack.

## Project scope

The planned equipment consists of 15 Milesight EM320-TH-868M temperature and humidity sensors and 3 UG65-868M-EA LoRaWAN gateways. The current simulator generates synthetic readings for 15 sensors; it does not represent actual measurements or validate physical radio coverage.

The intended pipeline is EM320-TH → LoRaWAN → UG65 network server → MQTT → Telegraf → InfluxDB → Grafana. The simulator publishes illustrative decoded MQTT messages. The real gateway's MQTT payload and device integration still need to be verified against physical equipment.

## Files

- [Capstone proposal (IEEE-style Word document)](Capstone_Proposal_IEEE.docx): research questions, objectives and evaluation plan. Its formatting has not been verified against a university template.
- [Capstone proposal (Markdown)](CAPSTONE_PROPOSAL.md): readable version of the proposal.
- [AI and authorship declaration (unsigned draft)](SRC_Ethics_230557_230426.pdf): students must review and sign before submission.
- [Capstone presentation](Capstone_Proposal_Profood_Redesigned.pptx): slides, hardware photographs and simulated Grafana screenshots.
- `milesight_simulator.py`: generates simulated readings for 15 sensors.
- `build_config.py`: generates Telegraf, Grafana dashboard and alert configuration.
- `simulator.py`: Modbus test simulator and shared channel definitions.
- `test_mvp.py`: automated simulator and configuration tests.

## Test

Requires Python 3.11 or newer. From this directory:

```bash
python -m unittest test_mvp -v
python build_config.py generated/milesight --profile milesight --mqtt-broker tcp://127.0.0.1:1883 --high-threshold 8 --freshness-seconds 60
```

The threshold is a demonstration value, not an approved food-safety limit. Running the complete pipeline also requires an MQTT broker, Telegraf, InfluxDB 2.x and Grafana; generated configuration needs environment-specific credentials and secure deployment settings. Do not expose the database or application services to the public internet.

## Known limitations

The current profile expects a particular flattened JSON shape. The actual gateway integration, duplicate handling, radio coverage, physical sensor accuracy and notification delivery are unverified. Historical retransmission with the original sensor timestamp is not implemented. Fifteen sensors monitor fifteen measurement points.

## Research

The evaluation proposes to assess telemetry completeness and latency, temperature agreement against a reference instrument, alarm behavior and resilience under communication failures. Experimental targets and site acceptance criteria require approval; no field results are claimed.

Central Asian University, Engineering School, Computer Science. Project contributors: Saidakbar Ubaydullin and Shoxjaxon Kurbanov. Supervisor: Professor Eugene Castro.
