"""Read-only Adventurer 4 discovery on the Linux server's directly connected LANs."""

from concurrent.futures import ThreadPoolExecutor
from ipaddress import IPv4Interface, IPv4Network
import json
import re
import socket
import subprocess

from ffadv4manager.core.client import FlashForgeClient
from ffadv4manager.core.control import ControlBusy
from ffadv4manager.core.discovery import DEFAULT_PORT

PRIVATE_LANS = tuple(map(IPv4Network, ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')))
LAN_LINKS = {None, 'bond', 'team', 'vlan'}
MAX_HOSTS = 4096


def lan_hosts():
    try:
        links = json.loads(subprocess.check_output(
            ['ip', '-j', '-d', '-4', 'address', 'show', 'up'], timeout=3,
        ))
    except FileNotFoundError as error:
        raise RuntimeError('Printer discovery requires iproute2 on the Linux server.') from error

    # Include bridges attached to physical LAN links, not container-only bridges.
    lan_devices = set()
    for link in links:
        if link.get('linkinfo', {}).get('info_kind') in LAN_LINKS:
            lan_devices.add(link['ifname'])
            if link.get('master'):
                lan_devices.add(link['master'])

    local_ips, networks = set(), set()
    for link in links:
        on_lan = (link['ifname'] in lan_devices
                  and {'BROADCAST', 'LOWER_UP'}.issubset(link.get('flags', ())))
        for address in link.get('addr_info', ()):
            interface = IPv4Interface(f"{address['local']}/{address['prefixlen']}")
            local_ips.add(interface.ip)
            if on_lan and any(interface.network.subnet_of(lan) for lan in PRIVATE_LANS):
                networks.add(interface.network)

    hosts = set()
    for network in networks:
        if network.num_addresses <= MAX_HOSTS:
            hosts.update(address for address in network.hosts() if address not in local_ips)
            if len(hosts) <= MAX_HOSTS:
                continue
        raise ValueError(f'Printer discovery supports up to {MAX_HOSTS} addresses on directly connected LANs.')
    if not hosts:
        raise ValueError('No directly connected private IPv4 LAN found on the Linux server.')
    return map(str, sorted(hosts))


def identify_adventurer4(host):
    """Use M115, not an advertised name or the open port, as model evidence."""
    try:
        info = FlashForgeClient(host, DEFAULT_PORT, timeout=1).info()
    except (OSError, ControlBusy):
        return None
    fields = {re.sub(r'[\s_-]+', '', key.casefold()): value for key, value in info.items()}
    model = re.sub(r'[\s_-]+', '', fields.get('machinetype', '').casefold())
    if model not in ('adventurer4', 'flashforgeadventurer4'):
        return None
    return {'name': fields.get('machinename') or 'Adventurer 4', 'ip': host, 'port': DEFAULT_PORT}


def _probe(host):
    # Avoid acquiring a printer-control lock for addresses with no open TCP port.
    try:
        with socket.create_connection((host, DEFAULT_PORT), timeout=0.6):
            pass
    except OSError:
        return None
    return identify_adventurer4(host)


def discover_adventurer4():
    hosts = lan_hosts()
    with ThreadPoolExecutor(max_workers=96) as pool:
        return [device for device in pool.map(_probe, hosts) if device is not None]
