import http.client
import http.server
import sys
import tempfile
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from senders.dlna_sender import (
    AV_TRANSPORT,
    _RangeHandler,
    _find_service,
    _soap,
    _xml_values,
    is_castbay_renderer,
)


class DlnaDescriptionTests(unittest.TestCase):
    def test_finds_relative_av_transport_control_url(self):
        xml = b'''<root><device><serviceList>
        <service><serviceType>urn:schemas-upnp-org:service:AVTransport:1</serviceType>
        <controlURL>/upnp/control/avtransport</controlURL></service>
        </serviceList></device></root>'''
        self.assertEqual("/upnp/control/avtransport", _find_service(xml, AV_TRANSPORT))

    def test_missing_service_returns_none(self):
        self.assertIsNone(_find_service(b"<root><device/></root>", AV_TRANSPORT))

    def test_identifies_castbay_by_manufacturer_and_model(self):
        description = b"""<root><device>
        <manufacturer>CastBay</manufacturer><modelName>CastBay</modelName>
        </device></root>"""
        self.assertTrue(is_castbay_renderer(description))
        self.assertFalse(is_castbay_renderer(b"<root><device><modelName>Google TV</modelName></device></root>"))

    def test_xml_values_ignore_namespaces(self):
        xml = b'''<s:Envelope xmlns:s="urn:s"><s:Body><u:Info xmlns:u="urn:u">
        <CurrentTransportState>PLAYING</CurrentTransportState></u:Info></s:Body></s:Envelope>'''
        self.assertEqual("PLAYING", _xml_values(xml)["CurrentTransportState"])


class RangeServerTests(unittest.TestCase):
    def test_supports_head_and_byte_ranges(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "castbay-test.mp4"
            path.write_bytes(b"0123456789")
            server = ThreadingHTTPServer(("127.0.0.1", 0), partial(_RangeHandler, directory=directory))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                connection = http.client.HTTPConnection("127.0.0.1", server.server_port)
                connection.request("HEAD", "/castbay-test.mp4")
                response = connection.getresponse()
                self.assertEqual(200, response.status)
                self.assertEqual("10", response.getheader("Content-Length"))
                response.read()
                connection.request("GET", "/castbay-test.mp4", headers={"Range": "bytes=3-6"})
                response = connection.getresponse()
                self.assertEqual(206, response.status)
                self.assertEqual("bytes 3-6/10", response.getheader("Content-Range"))
                self.assertEqual(b"3456", response.read())
                connection.close()
            finally:
                server.shutdown()
                server.server_close()


class SoapRequestTests(unittest.TestCase):
    def test_posts_action_and_escapes_arguments(self):
        captured = {}

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def do_POST(self):
                captured["action"] = self.headers.get("SOAPAction")
                captured["body"] = self.rfile.read(int(self.headers["Content-Length"]))
                payload = (b'<s:Envelope xmlns:s="urn:s"><s:Body><u:Ok xmlns:u="urn:u">'
                           b'<Result>accepted</Result></u:Ok></s:Body></s:Envelope>')
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            values = _soap(
                "http://127.0.0.1:{}/control".format(server.server_port),
                AV_TRANSPORT,
                "SetAVTransportURI",
                {"CurrentURI": "http://host/a?x=1&y=2"},
            )
            self.assertEqual("accepted", values["Result"])
            self.assertEqual('"{}#SetAVTransportURI"'.format(AV_TRANSPORT), captured["action"])
            self.assertIn(b"x=1&amp;y=2", captured["body"])
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
