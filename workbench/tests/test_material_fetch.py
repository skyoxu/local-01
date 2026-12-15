"""Synthetic source boundaries for Local 01 (ADR-0031)."""

from io import BytesIO
from socket import AF_INET
from time import monotonic
from unittest import TestCase
from unittest.mock import DEFAULT, patch
from workbench import material_fetch as m
from workbench.paths import ProjectError


class SourceTests(TestCase):
    def test_public_https_only(self):
        for url in ("http://example.org/a.txt", "file:///C:/a.txt", "https://user@example.org/a.txt",
                    "https://gdd.example.invalid/a.txt",
                    "https://github.com/a.txt", "https://raw.githubusercontent.com/a.txt",
                    "https://example.org:8080/a.txt", "https://127.0.0.1/a.txt", "https://example.org/%2fother.txt",
                    "https://example.org/a.PS1.txt", "https://example.org/archive.zip", "https://example.org/f.exe",
                    "https://example.org/f.bat", "https://example.org/x.js", "https://example.org/code.dll",
                    "https://example.org/x.7z", "https://example.org/a.rar", "https://example.org/f.msi"):
            with self.subTest(url=url), self.assertRaises(ProjectError):
                m.target(url, False)
        self.assertEqual(m.target("https://example.org/guide%20book.md?q=1", False),
                         ("example.org", "/guide%20book.md?q=1", "guide book.md"))

    def test_resolve_once_and_refuse_mixed_results(self):
        rows = [(AF_INET, 1, 6, "", ("93.184.216.34", 443))]
        with patch.object(m.socket, "getaddrinfo", return_value=rows) as resolver:
            self.assertEqual(m.address("example.org"), rows[0])
            resolver.assert_called_once()
            rows.append((AF_INET, 1, 6, "", ("192.168.1.3", 443)))
            with self.assertRaises(ProjectError):
                m.address("example.org")

    def test_fetch_rechecks_access_after_resolution_and_tls(self):
        endpoint = ("93.184.216.34", 443)
        for stage in ("resolution", "tls"):
            with (self.subTest(stage=stage), patch.object(m.socket, "getaddrinfo") as resolve,
                  patch.object(m.socket, "socket") as socket, patch.object(m.ssl, "create_default_context") as context,
                  patch.object(m, "HTTPSConnection") as https):
                revoked = False

                def revoke(*args, **kwargs):
                    nonlocal revoked
                    revoked = True
                    return DEFAULT

                def require_access():
                    if revoked:
                        raise ProjectError("access_expired", "Public access ended.")

                resolve.return_value = [(AF_INET, 1, 6, "", endpoint)]
                raw = socket.return_value.__enter__.return_value
                wrap = context.return_value.wrap_socket
                boundary = resolve if stage == "resolution" else wrap
                boundary.side_effect = revoke
                with self.assertRaises(ProjectError) as refusal:
                    m.fetch("https://example.org/guide.txt", before_request=require_access)
                self.assertEqual(refusal.exception.code, "access_expired")
                resolve.assert_called_once_with("example.org", 443, type=m.socket.SOCK_STREAM)
                if stage == "resolution":
                    raw.connect.assert_not_called()
                    wrap.assert_not_called()
                else:
                    raw.connect.assert_called_once_with(endpoint)
                    wrap.assert_called_once_with(raw, server_hostname="example.org")
                https.return_value.request.assert_not_called()
                https.return_value.getresponse.assert_not_called()

    def test_content_and_mime_must_agree(self):
        for name, media, data in (("notes.txt", "text/plain", b"MZsample"),
                                  ("article.md", "text/plain", b"PK\x03\x04archive"),
                                  ("notes.txt", "application/octet-stream", b"test"),
                                  ("page.pdf", "application/pdf", b"%PDF-1.4\n/JavaScript\n%%EOF"),
                                  ("photo.png", "image/png", b"plain text"),
                                  ("page.txt", "text/plain", b"<html>page</html>")):
            with self.subTest(name=name), self.assertRaises(ProjectError):
                m.validate_content(name, media, data)
        m.validate_content("paper.pdf", "application/pdf", b"%PDF-1.7\n%%EOF")
        m.validate_content("guide.md", "text/markdown", b"# Design")
        m.validate_content("notes.txt", "text/plain", b"hello")

    def test_no_redirect_no_oversize_no_truncation(self):
        for status, size in ((301, 1), (200, m.MAX_BYTES+1), (200, 11)):
            response = BytesIO(b"x")
            response.status = status
            response.getheader = {"Content-Length": str(size)}.get
            with self.assertRaises(ProjectError):
                m.receive(response, False, monotonic()+1)

    def test_visible_text_only(self):
        self.assertEqual(m.preview("text/html", b"<p>A</p><script>hidden</script><p>B</p>"),
                         {"text": "A\nB", "truncated": False})
