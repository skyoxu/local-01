"""Exercise actual loopback event framing without a model provider."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Event, Thread
import unittest

from workbench.opencode_reply import reply_stream


class OpenCodeReplyTests(unittest.TestCase):
    def test_only_selected_session_text_is_visible_before_the_request_finishes(self):
        finish = Event()
        first = Event()
        ended = Event()
        received = []

        class NativeEvents(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.end_headers()

                def send(kind, session, text):
                    frame = {"type": kind, "data": {"sessionID": session, "assistantMessageID": "answer",
                                                     "ordinal": 0, "delta": text}}
                    self.wfile.write(("data: " + json.dumps(frame) + "\n\n").encode("utf-8"))
                    self.wfile.flush()

                send("session.text.delta", "different-session", "FOREIGN")
                send("session.reasoning.delta", "chosen", "PRIVATE_REASONING")
                send("session.text.delta", "chosen", "first")
                finish.wait(5)
                send("session.text.delta", "chosen", " second")
                send("session.execution.succeeded", "chosen", "")

        def emit(delta):
            received.append(delta)
            (first if len(received) == 1 else ended).set()

        with ThreadingHTTPServer(("127.0.0.1", 0), NativeEvents) as server:
            server_thread = Thread(target=server.serve_forever, daemon=True)
            server_thread.start()
            try:
                with reply_stream("127.0.0.1", server.server_port, {}, "chosen", emit):
                    try:
                        self.assertTrue(first.wait(4))
                        self.assertEqual(received, ["first"])
                    finally:
                        finish.set()
                    self.assertTrue(ended.wait(4))
                    self.assertEqual(received, ["first", " second"])
            finally:
                server.shutdown()
                server_thread.join(timeout=4)
