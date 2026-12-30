import json
from socketserver import StreamRequestHandler, TCPServer
from threading import Thread

import pytest

from server import printer_discovery as discovery


def test_scope_uses_the_wifi_subnet_not_virtual_or_distant_networks(monkeypatch):
    def link(name, ip, kind=None, prefix=29):
        return {'ifname': name, 'flags': ['BROADCAST', 'LOWER_UP'],
                'linkinfo': {'info_kind': kind},
                'addr_info': [{'local': ip, 'prefixlen': prefix}]}

    links = [link('wlp1s0', '192.168.10.3'), link('enp2s0', '8.8.8.2'),
             link('docker0', '172.17.0.1', 'bridge', prefix=16),
             link('tun0', '10.10.10.1', 'tun')]
    monkeypatch.setattr(discovery.subprocess, 'check_output', lambda *_a, **_kw: json.dumps(links))
    assert list(discovery.lan_hosts()) == [f'192.168.10.{n}' for n in (1, 2, 4, 5, 6)]

    links[0] = link('wlp1s0', '192.168.10.3', prefix=16)
    with pytest.raises(ValueError, match='up to 4096 addresses'):
        discovery.lan_hosts()


def test_tcp_discovery_ignores_other_models_and_unrelated_services(monkeypatch):
    queries = []

    class Identity(StreamRequestHandler):
        def handle(self):
            query = self.rfile.readline(64)
            if query:
                queries.append(query)
                self.wfile.write(self.server.identity)

    printer, other, unrelated, offline = (f'127.80.0.{n}' for n in range(1, 5))
    with TCPServer((printer, 0), Identity) as ad4:
        port = ad4.server_address[1]
        ad4.identity = b'Machine Type: FlashForge Adventurer 4\r\nMachine Name: Workshop\r\nok\r\n'
        with TCPServer((other, port), Identity) as ad3, TCPServer((unrelated, port), Identity) as service:
            ad3.identity = b'Machine Type: Adventurer 3\r\nMachine Name: Adventurer 4\r\nok\r\n'
            service.identity = b'HTTP/1.1 400 Bad Request\r\n\r\n'
            servers = ad4, ad3, service
            threads = [Thread(target=server.serve_forever, kwargs={'poll_interval': .02}) for server in servers]
            for thread in threads:
                thread.start()
            try:
                monkeypatch.setattr(discovery, 'DEFAULT_PORT', port)
                monkeypatch.setattr(discovery, 'lan_hosts', lambda: iter((printer, other, unrelated, offline)))
                assert discovery.discover_adventurer4() == [{'name': 'Workshop', 'ip': printer, 'port': port}]
                assert queries == [b'~M115\r\n'] * 3
            finally:
                for server, thread in zip(servers, threads):
                    server.shutdown()
                    thread.join()
