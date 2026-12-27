#!/usr/bin/env python3
"""Monitor a real CastBay receiver and exercise DLNA at a fixed interval."""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from runner import (
    Adb,
    device_ipv4_addresses,
    diagnostic_events,
    find_ssdp,
    load_yaml,
    mdns_snapshot,
    matching_mdns_services,
    process_alive,
    port_listening,
    ssdp_snapshot,
)
from senders.dlna_sender import DlnaRegression


def due_projection(elapsed_seconds: float, interval_seconds: float, next_due_seconds: float) -> bool:
    return interval_seconds > 0 and elapsed_seconds >= next_due_seconds


def extract_pss_kb(output: str) -> Optional[int]:
    match = re.search(r"^\s*TOTAL PSS:\s*([\d,]+)", output, re.M)
    return int(match.group(1).replace(",", "")) if match else None


def memory_pss_summary(records: List[Dict[str, Any]]) -> Dict[str, Optional[int]]:
    samples = [cycle["memory_pss_kb"] for cycle in records
               if isinstance(cycle.get("memory_pss_kb"), int)]
    return {
        "samples": len(samples),
        "first": samples[0] if samples else None,
        "last": samples[-1] if samples else None,
        "min": min(samples) if samples else None,
        "max": max(samples) if samples else None,
        "delta": samples[-1] - samples[0] if samples else None,
    }


def write_checkpoint(directory: Path, summary: Dict[str, Any]) -> None:
    path = directory / "soak-result.json"
    temporary = directory / "soak-result.json.tmp"
    temporary.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def prepare_projection(adb: Adb, package: str) -> None:
    """Bring the receiver UI forward before sending media from the test host."""
    adb.shell("input keyevent KEYCODE_WAKEUP")
    adb.shell("monkey -p {} 1".format(package))


def _capture_failure(adb: Adb, package: str, directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    commands = {
        "logcat.txt": ("logcat", "-d", "-v", "threadtime", "-t", "5000"),
        "process-and-services.txt": ("shell", "dumpsys", "activity", "services", package),
        "device-properties.txt": ("shell", "getprop"),
    }
    for filename, command in commands.items():
        try:
            output = adb.run(*command, timeout=25, check=False)
        except Exception as error:
            output = "Unavailable: {}: {}".format(type(error).__name__, error)
        (directory / filename).write_text(output.rstrip() + "\n", encoding="utf-8")
    try:
        events = diagnostic_events(adb, package)
    except Exception as error:
        events = "Unavailable: {}: {}".format(type(error).__name__, error)
    (directory / "diagnostic-events.txt").write_text(events.rstrip() + "\n", encoding="utf-8")
    try:
        private_diagnostics = adb.shell(
            "run-as {} cat shared_prefs/diagnostics.xml".format(package), check=False
        )
    except Exception as error:
        private_diagnostics = "Unavailable: {}: {}".format(type(error).__name__, error)
    (directory / "diagnostics-private-snapshot.txt").write_text(
        private_diagnostics.rstrip() + "\n", encoding="utf-8"
    )
    try:
        snapshot = json.dumps(mdns_snapshot(), indent=2)
    except Exception as error:
        snapshot = "Snapshot failed: {}: {}".format(type(error).__name__, error)
    (directory / "mdns-snapshot.json").write_text(snapshot + "\n", encoding="utf-8")
    try:
        snapshot = ssdp_snapshot()
    except Exception as error:
        snapshot = "Snapshot failed: {}: {}".format(type(error).__name__, error)
    (directory / "ssdp-snapshot.txt").write_text(snapshot.rstrip() + "\n", encoding="utf-8")


def run(device_alias: str, device: Dict[str, Any], report_root: Path,
        duration_seconds: int, poll_seconds: int, cast_interval_seconds: int,
        state_timeout_seconds: float) -> int:
    package = str(device.get("package", "com.weenas.castbay"))
    serial = str(device.get("serial", "")).strip()
    if not serial:
        print("SKIP {}: no adb serial configured".format(device_alias))
        return 0
    report_dir = report_root / "{}-soak-{}".format(
        device_alias, datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    )
    report_dir.mkdir(parents=True, exist_ok=True)
    adb = Adb(serial, timeout=20)
    addresses = device_ipv4_addresses(adb)
    if not addresses and ":" in serial:
        addresses = [serial.rsplit(":", 1)[0]]
    if not addresses:
        print("FAIL: could not determine the target receiver IPv4 address")
        return 1

    adb.shell("monkey -p {} 1".format(package))
    started = time.monotonic()
    started_at = datetime.now(timezone.utc).isoformat()
    next_poll = started
    next_projection = cast_interval_seconds
    records: List[Dict[str, Any]] = []
    failure: Optional[str] = None
    interrupted = False
    summary: Dict[str, Any] = {
        "device": str(device.get("label", device_alias)),
        "package": package,
        "started_at": started_at,
        "duration_seconds_requested": duration_seconds,
        "duration_seconds_observed": 0.0,
        "poll_interval_seconds": poll_seconds,
        "dlna_interval_seconds": cast_interval_seconds,
        "status": "running",
        "failure": None,
        "cycles": records,
        "memory_pss_summary_kb": memory_pss_summary(records),
    }

    def checkpoint(status: str) -> None:
        summary["status"] = status
        summary["failure"] = failure
        summary["duration_seconds_observed"] = round(time.monotonic() - started, 1)
        summary["memory_pss_summary_kb"] = memory_pss_summary(records)
        write_checkpoint(report_dir, summary)

    checkpoint("running")

    try:
        while True:
            elapsed = time.monotonic() - started
            if elapsed >= duration_seconds:
                break
            cycle: Dict[str, Any] = {
                "elapsed_seconds": round(elapsed, 1),
                "recorded_at": datetime.now(timezone.utc).isoformat(),
                "checks": [],
            }
            alive, detail = process_alive(adb, package)
            cycle["checks"].append({"name": "process_alive", "passed": alive, "detail": detail})
            if not alive:
                failure = "Receiver process is not running"
            if alive:
                memory = adb.shell("dumpsys meminfo {}".format(package), check=False)
                cycle["memory_pss_kb"] = extract_pss_kb(memory)
            if failure is None:
                snapshot = mdns_snapshot(timeout_seconds=1.5)
                for service in ("_airplay._tcp.local.", "_raop._tcp.local.", "_castbay._tcp.local."):
                    matches = matching_mdns_services(snapshot, service, addresses)
                    listening = [
                        item for item in matches
                        if port_listening(adb, int(item["port"]), "tcp")[0]
                    ]
                    passed = bool(listening)
                    if listening:
                        item = listening[0]
                        detail = "{} port={} advertised by target and listening".format(
                            item["name"], item["port"]
                        )
                    elif matches:
                        detail = "Target advertised {} but no advertised TCP port was listening".format(service)
                    else:
                        detail = "No target-address service found in the mDNS snapshot for {}".format(service)
                    cycle["checks"].append({"name": "mdns:" + service, "passed": passed, "detail": detail})
                    if not passed:
                        failure = "Missing mDNS service {}".format(service)
                        break
            if failure is None:
                passed, detail = find_ssdp(
                    "urn:schemas-upnp-org:device:MediaRenderer:1", 4.0, addresses
                )
                cycle["checks"].append({"name": "ssdp:MediaRenderer", "passed": passed, "detail": detail})
                if not passed:
                    failure = "Missing DLNA MediaRenderer SSDP response"

            if failure is None and due_projection(elapsed, cast_interval_seconds, next_projection):
                prepare_projection(adb, package)
                sender = DlnaRegression(addresses, report_dir, state_timeout=state_timeout_seconds)
                try:
                    checks = sender.run()
                    cycle["dlna_projection"] = [
                        {"name": item.name, "passed": item.passed, "detail": item.detail}
                        for item in checks
                    ]
                    for item in checks:
                        print("  projection {} {}".format(
                            "PASS" if item.passed else "FAIL", item.name
                        ), flush=True)
                except Exception as error:
                    cycle["dlna_projection"] = [
                        {"name": item.name, "passed": item.passed, "detail": item.detail}
                        for item in sender.checks
                    ]
                    cycle["dlna_projection_error"] = "{}: {}".format(type(error).__name__, error)
                    failure = "DLNA projection failed: {}".format(type(error).__name__)
                    for item in sender.checks:
                        print("  projection {} {}".format(
                            "PASS" if item.passed else "FAIL", item.name
                        ), flush=True)
                while next_projection <= elapsed:
                    next_projection += cast_interval_seconds

            records.append(cycle)
            checkpoint("failed" if failure else "running")
            print("cycle {}: {}".format(len(records), "FAIL" if failure else "PASS"), flush=True)
            if failure:
                break
            next_poll += poll_seconds
            remaining = min(duration_seconds - (time.monotonic() - started), next_poll - time.monotonic())
            if remaining > 0:
                time.sleep(remaining)
    except KeyboardInterrupt:
        interrupted = True

    if failure:
        _capture_failure(adb, package, report_dir)
    checkpoint("interrupted" if interrupted else "failed" if failure else "passed")
    print("{} after {:.1f}s; report saved locally".format(summary["status"], summary["duration_seconds_observed"]))
    return 130 if interrupted else 1 if failure else 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", required=True, help="Alias from devices.local.yaml")
    parser.add_argument("--config", type=Path, default=Path(__file__).resolve().parent / "devices.local.yaml")
    parser.add_argument("--reports", type=Path, default=Path(__file__).resolve().parent / "reports")
    parser.add_argument("--duration-seconds", type=int, default=24 * 60 * 60)
    parser.add_argument("--poll-seconds", type=int, default=60)
    parser.add_argument("--cast-interval-seconds", type=int, default=60 * 60)
    parser.add_argument("--state-timeout-seconds", type=float, default=12.0)
    args = parser.parse_args(argv)
    if min(args.duration_seconds, args.poll_seconds, args.cast_interval_seconds) <= 0:
        parser.error("duration and intervals must be positive")
    if not args.config.exists():
        print("Device config not found; copy devices.example.yaml to devices.local.yaml", file=sys.stderr)
        return 2
    devices = load_yaml(args.config).get("devices", {})
    device = devices.get(args.device)
    if not device:
        print("Unknown device alias", file=sys.stderr)
        return 2
    return run(args.device, device, args.reports, args.duration_seconds,
               args.poll_seconds, args.cast_interval_seconds, args.state_timeout_seconds)


if __name__ == "__main__":
    sys.exit(main())
