# CastBay receiver test framework

This runner drives a real Android receiver with ADB and checks discovery and media controls from
the Mac running the tests. Scenarios are YAML files containing ordered actions, assertions, and
timeouts. Reports are local artifacts; this tool does not upload logs or diagnostics.

## Setup

    cd tools/test-framework
    python3.12 -m venv .venv
    source .venv/bin/activate
    python -m pip install --require-hashes -r requirements.txt
    cp devices.example.yaml devices.local.yaml

Set the serial for each available alias to its ADB serial (USB or host:port). Keep
devices.local.yaml private; it is ignored by Git. An empty serial is reported as skipped.

## Run

    python runner.py --device google_tv --scenario cold-start
    python runner.py --device google_tv --scenario dlna-playback
    python runner.py --device sony --scenario all --seed 537
    python soak.py --device google_tv --duration-seconds 86400 --poll-seconds 60 --cast-interval-seconds 3600

The seed is recorded in reports as a reserved reproducibility input. This stage does not run
random actions. The all scenario runs every YAML case, including the 10-minute background and
screen-off cases and the Wi-Fi disconnect/reconnect case. The Wi-Fi case schedules an on-device
Wi-Fi re-enable before disabling Wi-Fi, then reconnects ADB; only run it on a test receiver. A
receiver with Wi-Fi disabled (for example, one using Ethernet) reports this Wi-Fi-only case as
skipped instead of failing the device suite.
The DLNA playback case requires FFmpeg. It generates a local synthetic video with a sine tone,
serves it to the selected TV, and verifies Play, advancing position, Pause, Seek, Resume, Stop,
and a volume change/restore through real UPnP SOAP requests. The generated media is removed after
the run; test reports remain local.
The soak command keeps the receiver waiting screen in the foreground, defaults to 24 hours, checks
process and discovery once per minute from one mDNS snapshot matched to the target receiver address
and advertised TCP listeners, records process PSS samples, and runs the same DLNA
playback/control sequence every hour. It wakes and foregrounds the receiver before each projection;
this is required on Google TV because Android blocks the DLNA player's background activity launch.
The JSON report is atomically checkpointed after every poll and includes first/last/min/max PSS
values, so completed evidence survives an interrupted run. Use a short `--duration-seconds` and
`--cast-interval-seconds` only for smoke tests; they do not replace the full 24-hour acceptance run.

To verify failure evidence collection, deliberately stop CastBay at its first process assertion:

    python runner.py --device google_tv --scenario cold-start --inject-process-kill

The expected result is a failed scenario and a report directory containing logcat.txt,
diagnostic-events.txt, mdns-snapshot.json, ssdp-snapshot.txt, device/service state, and the
best-effort on-device diagnostics snapshot. The runner then launches CastBay again.

## Discovery coverage

- DNS-SD/mDNS: _airplay._tcp.local. and _raop._tcp.local. on the port each target TV advertises,
  verified against that TV's TCP listener table; _castbay._tcp.local. for CastBay Link.
- DLNA: SSDP M-SEARCH for the MediaRenderer device type on UDP port 1900. This is not mDNS.
- DLNA media: generated synthetic audio/video is served from the Mac and the receiver's
  AVTransport and RenderingControl responses are checked end to end.
- MiPlay: the app accepts MiPlay-compatible audio through the AirPlay/miconnect listener; it is
  not a separate advertised DNS-SD service, so discovery assertions do not invent a MiPlay record.
- AirPlay audio, AirPlay mirroring, and Xiaomi MiPlay require a real sender and are not simulated
  by this tool. Use the manual matrix in `manual/mobile-senders.md`; the report must identify
  these as manual or unverified unless a real session was observed.
- Additional YAML assertions can check process lifetime, /proc/net/tcp* or /proc/net/udp*
  listener state, and matching diagnostic events in logcat.

Reports can include LAN addresses and device identifiers. Keep reports/ local and review/redact
artifacts before sharing them.

## Tests

    python -m unittest discover -s tests -v
