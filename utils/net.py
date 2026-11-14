"""Safe URL download (SSRF protected)."""
import os
import socket
import ipaddress
from urllib.parse import urlparse, urljoin

import requests

from core import config as cfg


def safe_download(url: str, max_bytes: int = cfg.FETCH_MAX):
    for _ in range(5):
        p = urlparse(url)
        if p.scheme not in ("http", "https") or not p.hostname:
            raise ValueError("Sirf http/https URL allowed hai.")
        port = p.port or (443 if p.scheme == "https" else 80)
        for _f, _t, _p, _c, sa in socket.getaddrinfo(p.hostname, port):
            ip = ipaddress.ip_address(sa[0])
            if (ip.is_private or ip.is_loopback or ip.is_link_local
                    or ip.is_reserved or ip.is_multicast or ip.is_unspecified):
                raise ValueError("Private/internal address allowed nahi.")
        r = requests.get(url, stream=True, timeout=30, allow_redirects=False)
        if r.status_code in (301, 302, 303, 307, 308):
            url = urljoin(url, r.headers.get("Location", ""))
            r.close()
            continue
        r.raise_for_status()
        buf = bytearray()
        for chunk in r.iter_content(256 * 1024):
            buf.extend(chunk)
            if len(buf) > max_bytes:
                r.close()
                raise ValueError(f"File {max_bytes // 1024 // 1024}MB se badi hai.")
        return bytes(buf), os.path.basename(urlparse(url).path) or "download"
    raise ValueError("Bahut zyada redirects.")
