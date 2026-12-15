"""Bounded, credential-free public reading and material import (ADR-0031, ADR-0035)."""

from html.parser import HTMLParser
from http.client import HTTPSConnection, HTTPException
from ipaddress import ip_address
import re
import socket
import ssl
from time import monotonic
from urllib.parse import quote, unquote, urlsplit

from .paths import ProjectError, validate_name
from .request_policy import source_allowed


MAX_BYTES = 10 * 1024 * 1024
MEDIA = {
    ".txt": ("text/plain",), ".md": ("text/plain", "text/markdown", "text/x-markdown"),
    ".pdf": ("application/pdf",), ".png": ("image/png",), ".jpg": ("image/jpeg",),
    ".jpeg": ("image/jpeg",), ".webp": ("image/webp",), ".gif": ("image/gif",),
}
_HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
_FORBIDDEN = re.compile(
    r"\.(?:exe|com|msi|msp|mst|scr|dll|bat|cmd|ps1|vbs|js|mjs|hta|jar|iso|lnk|url|"
    r"zip|rar|7z|gz|tar|xz|bz2|cab|apk|dmg|sh|py|svg|reg|wsf)(?:\W|$)", re.I)
_ACTIVE = re.compile(rb"/(?:JavaScript|JS|Launch|EmbeddedFile|OpenAction|RichMedia|XFA)\b", re.I)


def fail(code="material_type"):
    raise ProjectError(code, "Unable to import this material. Check the public URL and file type.")


def filename(name):
    validate_name(name)
    if (len(name.encode("utf-16-le")) > 240 or name[0] == "." or _FORBIDDEN.search(name)
            or re.search(r"[\u200b-\u200f\u202a-\u202e\u2066-\u2069%]", name)):
        fail()
    base, dot, suffix = name.rpartition(".")
    if not base.strip(" .") or not dot or "." + suffix.lower() not in MEDIA:
        fail()
    return "." + suffix.lower()


def target(url, read):
    if not isinstance(url, str) or not 1 <= len(url) <= 2048 or re.search(r"[\s\\\x00-\x1f\x7f]", url):
        fail("material_url")
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        decoded = unquote(parts.path, errors="strict")
        if (parts.scheme != "https" or parts.netloc.lower() not in (host, host + ":443")
                or not _HOST.fullmatch(host) or len(host) > 253 or not source_allowed(url)
                or host.endswith((".internal", ".local", ".lan", ".localhost", ".home", ".onion"))
                or host in ("local01.example.invalid", "gdd.example.invalid", "ghcr.io", "gh.io")
                or _FORBIDDEN.search(unquote(parts.path + "?" + parts.query))
                or re.search(r"[\x00-\x1f\\\x7f]", decoded) or ".." in decoded.split("/")):
            fail("material_url")
        name = unquote(parts.path.rsplit("/", 1)[-1], errors="strict")
        if not read:
            filename(name)
        resource = quote(parts.path or "/", safe="/%:@!$&'()*+,;=-._~")
        if parts.query:
            resource += "?" + quote(parts.query, safe="/%:@!$&'()*+,;=?-._~")
        return host, resource, name
    except ValueError:
        fail("material_url")


def address(host):
    # Resolve once. Connect directly to a validated numeric endpoint, using
    # the original DNS name only for certificate verification, SNI and Host.
    answers = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    if not answers:
        fail("material_fetch")
    for family, _, _, _, endpoint in answers:
        ip = ip_address(endpoint[0])
        if (not ip.is_global or ip.is_multicast or ip.is_reserved or
                (ip.version == 6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo))):
            fail("material_url")
    return next((row for row in answers if row[0] == socket.AF_INET), answers[0])


def receive(response, read, end):
    if response.status != 200:
        fail("material_redirect" if 300 <= response.status < 400 else "material_fetch")
    if response.getheader("Content-Encoding", "identity").lower() != "identity":
        fail()
    if response.getheader("Content-Disposition") and _FORBIDDEN.search(unquote(response.getheader("Content-Disposition"))):
        fail()
    media = response.getheader("Content-Type", "").split(";")[0].strip().lower()
    limit = 2 * 1024 * 1024 if read else MAX_BYTES
    size = response.getheader("Content-Length")
    if size is not None and (not size.isdigit() or int(size) > limit):
        fail("material_size")
    data = bytearray()
    while True:
        if monotonic() > end:
            fail("material_fetch")
        piece = response.read1(min(65536, limit + 1 - len(data)))
        if not piece:
            break
        data.extend(piece)
        if len(data) > limit:
            fail("material_size")
    if not data or (size is not None and len(data) != int(size)):
        fail("material_fetch")
    return media, bytes(data)


def fetch(url, *, read=False, before_request):
    host, resource, name = target(url, read)
    try:
        before_request()
        end = monotonic() + 20
        family, _, _, _, endpoint = address(host)
        context = ssl.create_default_context()
        connection = HTTPSConnection(host, timeout=7, context=context)
        with socket.socket(family, socket.SOCK_STREAM) as raw:
            raw.settimeout(7)
            before_request()
            raw.connect(endpoint)
            with context.wrap_socket(raw, server_hostname=host) as tls:
                connection.sock = tls
                before_request()
                connection.request("GET", resource, headers={"Accept-Encoding": "identity", "Connection": "close"})
                with connection.getresponse() as response:
                    media, data = receive(response, read, end)
        if read:
            return preview(media, data)
        validate_content(name, media, data)
        return name, data
    except (ValueError, HTTPException, OSError) as error:
        raise ProjectError("material_fetch", "Unable to read the public HTTPS source.") from error


def text_data(data):
    if data.startswith((b"MZ", b"PK\x03\x04", b"Rar!", b"#!", b"%PDF-")):
        fail()
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        fail()
    if not text.strip() or re.search(r"[\x00-\x08\x0b\x0e-\x1f\x7f]", text):
        fail()
    return text


def validate_content(name, media, data):
    suffix = filename(name)
    if media not in MEDIA[suffix] or len(data) > MAX_BYTES:
        fail()
    if suffix in (".txt", ".md"):
        if re.match(r"(?is)\s*(?:<!doctype|<html|<svg|<script|@echo off|#!)", text_data(data)):
            fail()
        return
    if suffix == ".pdf":
        if not (data.startswith(b"%PDF-") and data.rstrip().endswith(b"%%EOF") and not _ACTIVE.search(data)):
            fail()
    elif suffix == ".png":
        if not (data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR") and data.endswith(b"IEND\xaeB\x60\x82")):
            fail()
    elif suffix in (".jpg", ".jpeg"):
        if not (data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9")):
            fail()
    elif suffix == ".gif":
        if not (data.startswith((b"GIF87a", b"GIF89a")) and data.endswith(b";")):
            fail()
    elif suffix == ".webp":
        if not (data.startswith(b"RIFF") and data[8:12] == b"WEBP" and int.from_bytes(data[4:8], "little") + 8 == len(data)):
            fail()
    else:
        fail()


class _Article(HTMLParser):
    def __init__(self):
        super().__init__()
        self.lines = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "template", "noscript", "svg"):
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style", "template", "noscript", "svg"):
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden and data.strip():
            self.lines.append(data.strip())


def preview(media, data):
    if media not in ("text/html", "text/plain", "text/markdown", "text/x-markdown"):
        fail()
    text = text_data(data)
    if media == "text/html":
        article = _Article()
        article.feed(text)
        article.close()
        text = "\n".join(article.lines)
    if not text.strip():
        fail()
    return {"text": text[:24000], "truncated": len(text) > 24000}
