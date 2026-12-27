#!/usr/bin/env python3
"""Send synthetic media to a CastBay DLNA renderer and verify transport controls."""

from __future__ import annotations

import ipaddress
import socket
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple


AV_TRANSPORT = "urn:schemas-upnp-org:service:AVTransport:1"
RENDERING_CONTROL = "urn:schemas-upnp-org:service:RenderingControl:1"
MEDIA_RENDERER = "urn:schemas-upnp-org:device:MediaRenderer:1"
SOAP_ENVELOPE = "http://schemas.xmlsoap.org/soap/envelope/"
SSDP_GROUP = ("239.255.255.250", 1900)


@dataclass
class SenderCheck:
    name: str
    passed: bool
    detail: str


@dataclass
class RendererEndpoints:
    address: str
    av_transport: str
    rendering_control: Optional[str]


def _tag_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _xml_values(payload: bytes) -> Dict[str, str]:
    root = ET.fromstring(payload)
    return {_tag_name(element.tag): (element.text or "").strip()
            for element in root.iter() if element is not root}


def _find_service(description: bytes, service_type: str) -> Optional[str]:
    root = ET.fromstring(description)
    for service in root.iter():
        if _tag_name(service.tag) != "service":
            continue
        fields = {_tag_name(child.tag): (child.text or "").strip() for child in service}
        if fields.get("serviceType") == service_type and fields.get("controlURL"):
            return fields["controlURL"]
    return None


def is_castbay_renderer(description: bytes) -> bool:
    values = _xml_values(description)
    return (values.get("manufacturer", "").casefold() == "castbay"
            and values.get("modelName", "").casefold() == "castbay")


def _interface_for(target: str) -> str:
    family = socket.AF_INET6 if ":" in target else socket.AF_INET
    with socket.socket(family, socket.SOCK_DGRAM) as probe:
        probe.connect((target, 9))
        return probe.getsockname()[0]


def discover_renderer(expected_addresses: Iterable[str], timeout_seconds: float = 6.0) -> RendererEndpoints:
    """Discover only a MediaRenderer whose SSDP source address belongs to the target TV."""
    expected = {str(ipaddress.ip_address(address)) for address in expected_addresses}
    if not expected:
        raise RuntimeError("No target TV address was supplied")
    message = (
        "M-SEARCH * HTTP/1.1\r\n"
        "HOST: 239.255.255.250:1900\r\n"
        'MAN: "ssdp:discover"\r\n'
        "MX: 2\r\n"
        "ST: {}\r\n\r\n".format(MEDIA_RENDERER)
    ).encode("ascii")
    deadline = time.monotonic() + timeout_seconds
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP) as client:
        client.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        client.settimeout(0.4)
        next_query = 0.0
        while time.monotonic() < deadline:
            now = time.monotonic()
            if now >= next_query:
                client.sendto(message, SSDP_GROUP)
                next_query = now + 1.0
            try:
                response, source = client.recvfrom(8192)
            except socket.timeout:
                continue
            if source[0] not in expected:
                continue
            headers: Dict[str, str] = {}
            for line in response.decode("iso-8859-1", errors="replace").splitlines()[1:]:
                if ":" in line:
                    key, value = line.split(":", 1)
                    headers[key.strip().lower()] = value.strip()
            location = headers.get("location")
            if headers.get("st", "").lower() != MEDIA_RENDERER.lower() or not location:
                continue
            with urllib.request.urlopen(location, timeout=5) as response_body:
                description = response_body.read(1_000_000)
            if not is_castbay_renderer(description):
                continue
            base = location
            av_path = _find_service(description, AV_TRANSPORT)
            if not av_path:
                continue
            rc_path = _find_service(description, RENDERING_CONTROL)
            return RendererEndpoints(
                source[0], urllib.parse.urljoin(base, av_path),
                urllib.parse.urljoin(base, rc_path) if rc_path else None,
            )
    raise TimeoutError("No matching CastBay DLNA renderer appeared before timeout")


def _soap(control_url: str, service: str, action: str,
          arguments: Optional[Dict[str, str]] = None, timeout: float = 6.0) -> Dict[str, str]:
    args = "".join("<{}>{}</{}>".format(key, _xml_escape(value), key)
                   for key, value in (arguments or {}).items())
    body = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<s:Envelope xmlns:s="{}" s:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
        "<s:Body><u:{action} xmlns:u=\"{service}\">{args}</u:{action}></s:Body></s:Envelope>"
    ).format(SOAP_ENVELOPE, action=action, service=service, args=args).encode("utf-8")
    request = urllib.request.Request(
        control_url,
        data=body,
        headers={
            "Content-Type": 'text/xml; charset="utf-8"',
            "SOAPAction": '"{}#{}"'.format(service, action),
            "Connection": "close",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return _xml_values(response.read(1_000_000))
    except urllib.error.HTTPError as error:
        detail = error.read(4096).decode("utf-8", errors="replace")
        raise RuntimeError("{} failed with HTTP {}: {}".format(action, error.code, detail)) from error


def _xml_escape(value: str) -> str:
    return (value.replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;").replace("'", "&apos;"))


class _RangeHandler(SimpleHTTPRequestHandler):
    """A small HTTP media endpoint supporting common byte-range requests."""

    def log_message(self, format: str, *args: object) -> None:
        pass

    def do_HEAD(self) -> None:
        self._send_file(head_only=True)

    def do_GET(self) -> None:
        self._send_file(head_only=False)

    def _send_file(self, head_only: bool) -> None:
        if self.path.split("?", 1)[0] != "/castbay-test.mp4":
            self.send_error(404)
            return
        path = Path(self.directory or ".") / "castbay-test.mp4"
        try:
            length = path.stat().st_size
        except OSError:
            self.send_error(404)
            return
        start, end, partial_content = 0, length - 1, False
        range_header = self.headers.get("Range")
        if range_header:
            try:
                unit, value = range_header.split("=", 1)
                left, right = value.split("-", 1)
                if unit.lower() != "bytes":
                    raise ValueError("unsupported range unit")
                start = int(left) if left else max(0, length - int(right))
                end = int(right) if left and right else end
                if start < 0 or end < start or start >= length:
                    raise ValueError("range outside media")
                end = min(end, length - 1)
                partial_content = True
            except ValueError:
                self.send_error(416)
                return
        self.send_response(206 if partial_content else 200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if partial_content:
            self.send_header("Content-Range", "bytes {}-{}/{}".format(start, end, length))
        self.end_headers()
        if not head_only:
            with path.open("rb") as media:
                media.seek(start)
                remaining = end - start + 1
                while remaining:
                    chunk = media.read(min(64 * 1024, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)


def generate_media(output: Path, ffmpeg: str = "ffmpeg", duration_seconds: int = 50) -> None:
    """Create a synthetic moving test pattern with a sine tone; no external media is used."""
    output.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=15",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100",
        "-t", str(duration_seconds), "-c:v", "libx264", "-preset", "ultrafast",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k",
        "-movflags", "+faststart", str(output),
    ]
    result = subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
    if result.returncode:
        raise RuntimeError("FFmpeg media generation failed: {}".format(result.stdout.strip()))
    if not output.is_file() or output.stat().st_size < 4096:
        raise RuntimeError("FFmpeg did not produce a usable media file")


class DlnaRegression:
    def __init__(self, expected_addresses: Iterable[str], report_dir: Path,
                 ffmpeg: str = "ffmpeg", state_timeout: float = 12.0) -> None:
        self.expected_addresses = list(expected_addresses)
        self.report_dir = report_dir
        self.ffmpeg = ffmpeg
        self.state_timeout = state_timeout
        self.checks: List[SenderCheck] = []
        self.endpoints: Optional[RendererEndpoints] = None
        self.server: Optional[ThreadingHTTPServer] = None
        self.server_thread = None
        self.initial_volume: Optional[int] = None
        self.media_set = False

    def _check(self, name: str, passed: bool, detail: str) -> None:
        self.checks.append(SenderCheck(name, passed, detail))
        if not passed:
            raise RuntimeError("{} failed: {}".format(name, detail))

    def _transport_info(self) -> str:
        assert self.endpoints is not None
        values = _soap(self.endpoints.av_transport, AV_TRANSPORT, "GetTransportInfo", {"InstanceID": "0"})
        state = values.get("CurrentTransportState", "UNKNOWN").upper()
        return state

    def _wait_state(self, expected: str) -> str:
        deadline = time.monotonic() + self.state_timeout
        last = "UNKNOWN"
        while time.monotonic() < deadline:
            last = self._transport_info()
            if last == expected:
                return last
            time.sleep(0.25)
        return last

    def _position(self) -> float:
        assert self.endpoints is not None
        values = _soap(self.endpoints.av_transport, AV_TRANSPORT, "GetPositionInfo", {"InstanceID": "0"})
        value = values.get("RelTime", "")
        parts = value.split(":")
        if len(parts) != 3:
            return 0.0
        try:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
        except ValueError:
            return 0.0

    def run(self) -> List[SenderCheck]:
        media = self.report_dir / "castbay-test.mp4"
        try:
            self.report_dir.mkdir(parents=True, exist_ok=True)
            self.endpoints = discover_renderer(self.expected_addresses)
            self._check("DLNA renderer discovery", True, "target MediaRenderer responded to SSDP")
            generate_media(media, self.ffmpeg)
            route_address = _interface_for(self.endpoints.address)
            handler = partial(_RangeHandler, directory=str(self.report_dir))
            self.server = ThreadingHTTPServer((route_address, 0), handler)
            self.server.daemon_threads = True
            import threading
            self.server_thread = threading.Thread(target=self.server.serve_forever, daemon=True)
            self.server_thread.start()
            media_url = "http://{}:{}/castbay-test.mp4".format(route_address, self.server.server_port)
            _soap(self.endpoints.av_transport, AV_TRANSPORT, "SetAVTransportURI", {
                "InstanceID": "0", "CurrentURI": media_url, "CurrentURIMetaData": "",
            })
            self.media_set = True
            _soap(self.endpoints.av_transport, AV_TRANSPORT, "Play", {"InstanceID": "0", "Speed": "1"})
            state = self._wait_state("PLAYING")
            self._check("DLNA playback starts", state == "PLAYING", "transport state={}".format(state))
            first_position = self._position()
            deadline = time.monotonic() + self.state_timeout
            second_position = first_position
            while time.monotonic() < deadline and second_position <= first_position:
                time.sleep(0.8)
                second_position = self._position()
            self._check("DLNA position advances", second_position > first_position,
                        "position advanced from {:.2f}s to {:.2f}s".format(first_position, second_position))

            _soap(self.endpoints.av_transport, AV_TRANSPORT, "Pause", {"InstanceID": "0"})
            state = self._wait_state("PAUSED_PLAYBACK")
            self._check("DLNA pause", state == "PAUSED_PLAYBACK", "transport state={}".format(state))

            _soap(self.endpoints.av_transport, AV_TRANSPORT, "Seek", {
                "InstanceID": "0", "Unit": "REL_TIME", "Target": "0:00:10",
            })
            deadline = time.monotonic() + self.state_timeout
            seek_position = self._position()
            while time.monotonic() < deadline and seek_position < 8.0:
                time.sleep(0.25)
                seek_position = self._position()
            self._check("DLNA seek", seek_position >= 8.0,
                        "position after seek={:.2f}s".format(seek_position))

            _soap(self.endpoints.av_transport, AV_TRANSPORT, "Play", {"InstanceID": "0", "Speed": "1"})
            state = self._wait_state("PLAYING")
            self._check("DLNA resume", state == "PLAYING", "transport state={}".format(state))

            self._check_volume_roundtrip()
            _soap(self.endpoints.av_transport, AV_TRANSPORT, "Stop", {"InstanceID": "0"})
            state = self._wait_state("STOPPED")
            self._check("DLNA stop", state == "STOPPED", "transport state={}".format(state))
            return self.checks
        finally:
            if self.endpoints:
                try:
                    if self.initial_volume is not None:
                        self._set_volume(self.initial_volume)
                except Exception:
                    pass
                if self.media_set:
                    try:
                        _soap(self.endpoints.av_transport, AV_TRANSPORT, "Stop", {"InstanceID": "0"}, timeout=2)
                    except Exception:
                        pass
            if self.server:
                self.server.shutdown()
                self.server.server_close()
            try:
                media.unlink(missing_ok=True)
            except OSError:
                pass

    def _volume(self) -> int:
        assert self.endpoints is not None and self.endpoints.rendering_control is not None
        values = _soap(self.endpoints.rendering_control, RENDERING_CONTROL, "GetVolume", {
            "InstanceID": "0", "Channel": "Master",
        })
        return int(values["CurrentVolume"])

    def _set_volume(self, value: int) -> None:
        assert self.endpoints is not None and self.endpoints.rendering_control is not None
        _soap(self.endpoints.rendering_control, RENDERING_CONTROL, "SetVolume", {
            "InstanceID": "0", "Channel": "Master", "DesiredVolume": str(value),
        })

    def _wait_volume(self, expected: int) -> int:
        deadline = time.monotonic() + self.state_timeout
        actual = self._volume()
        while time.monotonic() < deadline and actual != expected:
            time.sleep(0.25)
            actual = self._volume()
        return actual

    def _check_volume_roundtrip(self) -> None:
        if not self.endpoints or not self.endpoints.rendering_control:
            self._check("DLNA volume control", False, "RenderingControl service is not advertised")
            return
        initial = self._volume()
        self.initial_volume = initial
        probe = initial + 10 if initial <= 90 else initial - 10
        self._set_volume(probe)
        observed = self._wait_volume(probe)
        self._check("DLNA volume control", observed == probe,
                    "volume changed {} -> {} -> {}".format(initial, probe, observed))
        self._set_volume(initial)
        restored = self._wait_volume(initial)
        self.initial_volume = None if restored == initial else initial
        self._check("DLNA volume restored", restored == initial,
                    "volume restored to {} (reported {})".format(initial, restored))
