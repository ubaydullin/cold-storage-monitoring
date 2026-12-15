# Design and Evaluation of a LoRaWAN Based Cold Storage Monitoring System

**Authors:** Saidakbar Ubaydullin (230557); Shoxjaxon Kurbanov (230426)  
**Institution and programme:** Central Asian University (CAU), Engineering School, Computer Science  
**Supervisor:** Professor Eugene Castro  
**Research site:** Profood  
**Submission date:** To be confirmed

**Abstract—** This proposal presents the design and evaluation of a monitoring system for refrigerated storage using 15 Milesight EM320-TH sensors and three UG65 gateways. The proposed architecture transfers LoRaWAN measurements through a network server and MQTT to Telegraf, InfluxDB and Grafana. The study will assess end-to-end data completeness, reporting and alarm latency, temperature agreement against a reference instrument, and communication resilience in metal enclosures. A staged approach combines simulator-based integration checks with physical, site-specific testing. The existing prototype accepts a simulated decoded MQTT payload; real-device interoperability, signal coverage, notifications and historical retransmission remain unverified. Results will be reported as measured outcomes with explicit denominators and limitations. The work aims to produce a reproducible deployment and evaluation method, rather than claim that a particular configuration is already reliable or compliant.

**Index Terms—** LoRaWAN, cold storage, Internet of Things, temperature monitoring, MQTT, InfluxDB, Grafana.

## I. INTRODUCTION

Temperature deviations in refrigerated storage can be missed between manual checks. Periodic telemetry and alerts may improve visibility, provided that sensor placement, network availability, timestamps and response procedures are validated. Wireless communication is attractive where cabling through refrigerated enclosures is difficult, but metal walls can attenuate radio signals. Prior work has explored LoRaWAN-based cold storage monitoring [1], while the manufacturer documents the sensing and gateway functions used in this proposal [2], [3]. These sources do not establish performance at the proposed site.

The proposed installation contains 15 sensors and three gateways at one Profood facility. Fifteen sensors provide 15 independent measurement points, not complete coverage of 24 refrigerators. The operating temperatures, measurement locations, frequency authorisation and acceptance thresholds require stakeholder confirmation. A prior 24-channel Modbus simulation is a different system and will not be presented as evidence of physical LoRaWAN performance.

## II. PROBLEM STATEMENT AND RESEARCH GAP

An operationally useful monitoring system must deliver timely, accurate and interpretable measurements despite radio obstructions and component outages. Product datasheets and laboratory claims cannot determine the packet delivery, alarm delay or recovery behaviour in a specific refrigerated facility. The project therefore addresses a local empirical gap: the performance of this selected sensor, gateway and software chain in the actual placement and operating conditions. The work is a site-specific engineering evaluation, not a claim that LoRaWAN cold-chain monitoring has not previously been studied.

## III. AIM, RESEARCH QUESTIONS AND OBJECTIVES

The aim is to design and evaluate an end-to-end monitoring prototype for 15 refrigerated measurement points, documenting its reliability and limitations before operational deployment.

RQ1: To what extent do sensor measurements reach InfluxDB and Grafana completely and within a useful time under normal operation and with refrigerator doors closed?

RQ2: How closely do measured temperatures agree with a traceable reference across the intended operating range and locations?

RQ3: What are the observed delays and outcomes for threshold alarms, recovery, loss of data and notification delivery?

RQ4: How do gateway placement, controlled gateway failure and network interruption affect delivery and recovery, including possible duplicate packets?

O1: Configure a 15-device LoRaWAN-to-MQTT-to-InfluxDB pipeline and dashboard; validate real device identity and payload contract.

O2: Quantify completeness and end-to-end delay for every sensor over a defined observation period, retaining missing observations in the denominator (RQ1).

O3: Compare sensor temperatures against a suitable reference and report bias, absolute differences and measurement uncertainty (RQ2).

O4: Run repeatable safe alarm, recovery and outage trials and measure detection and notification delays (RQ3–RQ4).

O5: Document coverage, data integrity, system security, operational limitations and recommendations for any expansion beyond 15 points (RQ1–RQ4).

## IV. PROPOSED SYSTEM AND SCOPE

The proposed path is EM320-TH → LoRaWAN → UG65 and a network server → MQTT → Telegraf → InfluxDB 2 → Grafana. The chosen bill of materials is 15 × EM320-TH-868M and 3 × UG65-868M-EA. Procurement selection does not prove that three gateways are required or that redundant operation works. Applicable 868 MHz channel plans, gateway version and legal use will be confirmed before operation.

The existing Milesight simulator publishes decoded flat JSON to a local MQTT topic. The collector maps a fixed set of 15 simulated names, stores temperature and optional humidity and battery data, and generates temperature dashboards and rules. Real UG65 payload shape, registration, MQTT integration, dual-gateway deduplication and operational notifications must be verified and adjusted as necessary. The current collector writes receipt time and does not implement timestamp-preserving historical replay. It cannot yet support claims of complete backfilling after outages.

## V. METHODOLOGY AND EVALUATION

The project uses design science and a staged engineering experiment. Stage A checks the simulated software path and failure handling without physical hardware. Stage B registers one real sensor and one gateway, verifies the decoded payload, identity, security and clock handling, and evaluates the most obstructed location. Stage C extends to all 15 points and performs controlled multi-gateway and outage tests. All physical experiments require site permission and must not compromise stored goods.

The planned observation window is 14 days after commissioning, subject to supervisor and site approval. Each sensor will use a documented reporting interval, initially 10 minutes where operationally suitable; Milesight documents a configurable reporting interval [4]. At 10 minutes, the nominal schedule gives 144 reports per sensor per day, or 30,240 scheduled reports across 15 sensors over 14 full days. Exclude only documented commissioning or planned maintenance windows decided before analysis, and report both excluded time and unadjusted counts. Record changes in interval and clock drift. Expected counts must be calculated from actual active time and configuration rather than assumed if settings differ.

**Completeness:** report unique valid sensor reports stored divided by expected scheduled reports, per sensor and overall; distinguish gateway reception, broker receipt and database storage where logs permit. Use frame counters or device sequence information to distinguish duplicates and retransmissions; if identifiers are unavailable, label the result an estimate. Report missingness by door condition and gateway scenario where observed, without treating repeated samples as independent devices.

**Latency:** record measurement, gateway, database and alarm timestamps when available, synchronised to a common clock. Calculate median and 95th percentile end-to-end delay from genuine measurement time; if that timestamp is unavailable, separately report gateway-to-database latency and do not call it measurement-to-storage latency. Report time synchronisation method and clock uncertainty.

**Temperature agreement:** pair each sensor with a calibrated or traceable reference suitable for the operating range. Record both instruments' uncertainty, stabilisation time and sampling times at no fewer than three safe, feasible temperature points spanning the intended operating range, or document constraints. Report mean signed difference, mean and maximum absolute difference, and the number of paired samples. Sensor specifications are not a substitute for calibration results.

**Alarms:** define safe per-location upper and lower thresholds, persistence and recovery criteria with the site. Conduct at least five controlled excursions and five recoveries on an isolated test setup for each evaluated condition; record missed alarms, false alarms, threshold crossing, Grafana firing and recovery times, and notification receipt when configured. Test No Data separately. A value of 8 °C in existing examples is a test value, not a food safety limit.

**Resilience:** test closed/open doors and at least three gateway states: all available, a selected gateway offline, and gateway restored. Also test a controlled broker or backhaul interruption. Compare per-device completeness, latency, duplicate count and time to recovery, and record received signal strength and signal-to-noise ratio if available. Three gateways do not by themselves guarantee failover. Do not equate delayed historical records with live measurements. The present prototype does not preserve original historical timestamps; full recovery is therefore an explicit development and validation item.

Acceptance targets are proposed for stakeholder approval: ≥95% scheduled-report completeness per sensor during the normal observation period, 95th-percentile measurement-to-database delay ≤2 configured reporting intervals when measurement time is available, and 100% detection and recovery in the planned controlled alarm trials. These are engineering targets, not verified results or food safety standards. If unavailable timestamps or insufficient trials prevent evaluation, mark the criterion not assessable. A sample of five trials cannot establish a high-confidence failure rate.

## VI. ETHICS, SECURITY AND RISKS

The study will minimise collection of personal data and avoid publishing site identifiers or device credentials without permission. Device keys and database credentials must be stored outside source control, with least-privilege access. The network architecture must comply with the host's deployment policy: database-only Podman, host-managed services, local backend and database bindings, one host Nginx for public HTTP(S), and nftables. The MQTT broker's reachability from gateways requires an explicitly approved private network and firewall design; the current local simulator broker does not establish a production topology. Avoid changing firewall or production services without the required review.

Risks include metallic shielding, temperature below the device's −30 °C lower limit [2], power and network loss, condensation, misconfigured regional radio settings, battery depletion, incompatible payload formats and late or undelivered notifications. Thresholds, escalation ownership and contingency procedures must be approved by the site. The study does not claim food-safety certification or replace existing safety controls.

## VII. WORK PLAN AND EXPECTED DELIVERABLES

The following relative schedule is provisional and depends on procurement and access: weeks 1–2 requirements and literature; weeks 3–4 simulated integration and measurement protocol; weeks 5–6 equipment commissioning and coverage survey; weeks 7–8 observation and controlled experiments; weeks 9–10 analysis, documentation and capstone report. The observation stage includes 14 full days where feasible. Delays will be recorded rather than concealing a shortened observation period.

Deliverables are the configured prototype and source documentation, inventory and sensor-location map, test protocol and anonymised measurement dataset, results with uncertainty and known limitations, and a final report with recommendations. Estimated procurement, installation and running costs will be included only if supported by quotations and within the approved capstone scope.

## VIII. EXPECTED CONTRIBUTION AND LIMITATIONS

The anticipated contribution is a documented, reproducible evaluation of a specific LoRaWAN monitoring chain in a metal-enclosed refrigeration environment, including data integrity and alarm behaviour. Performance cannot be generalised to other buildings, brands, products or radio configurations without additional experiments. The result is a proposal: hardware performance, threshold compliance, notification delivery and operational readiness remain to be established.

## REFERENCES

[1] “Vaccine Cold Storage Monitoring and Tracking using LoRaWAN,” IEEE Xplore, 2022. [Online]. Available: https://ieeexplore.ieee.org/document/9847784/. Accessed: Dec. 1, 2026.

[2] Milesight, “EM320-TH Datasheet.” [Online]. Available: https://resource.milesight.com/milesight/iot/document/em320-th-datasheet-en.pdf. Accessed: Dec. 1, 2026.

[3] Milesight, “UG65 Datasheet.” [Online]. Available: https://resource.milesight.com/milesight/iot/document/ug65-datasheet-en.pdf. Accessed: Dec. 1, 2026.

[4] Milesight, “EM320-TH General Setting.” [Online]. Available: https://www.milesight.com/products/docs/en/em320-th/steps/em320/general-setting.html. Accessed: Dec. 1, 2026.

