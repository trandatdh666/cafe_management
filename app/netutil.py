"""Find the address phones on the café Wi-Fi should use to reach this computer."""
import ipaddress
import socket


def lan_addresses():
    """All non-loopback IPv4 addresses of this machine, best candidates first."""
    found = []

    def add(ip):
        if ip and not ip.startswith("127.") and ip not in found:
            found.append(ip)

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 80))  # TEST-NET address: no packet is sent, just picks the default interface
            add(s.getsockname()[0])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            add(info[4][0])
    except OSError:
        pass

    def rank(ip):
        addr = ipaddress.ip_address(ip)
        if ip.startswith("192.168."):
            return 0  # typical home/shop Wi-Fi router
        if addr.is_private:
            return 1  # 10.x / 172.16-31.x
        return 2      # VPN / public-looking addresses (e.g. Radmin 26.x) – phones usually can't reach them

    return sorted(found, key=rank)


def best_lan_ip():
    addresses = lan_addresses()
    return addresses[0] if addresses else None
