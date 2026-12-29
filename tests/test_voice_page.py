"""The voice page: what it writes into a film and whom it answers."""
import json
from http.server import ThreadingHTTPServer
from pathlib import Path
import tempfile
import threading
import types
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from aov.scene import voice_page


class VoicePageTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name) / "film.json"
        self.path.write_text(json.dumps({"title": "Hồi một", "shots": [{"name": "a", "span": [1, 2]}]}))

    def tearDown(self):
        self.folder.cleanup()

    def test_a_choice_replaces_the_one_before_and_nothing_else(self):
        voice_page.choose(self.path, 9.0, {"media": 1})
        voice_page.choose(self.path, 5.0, {"media": 2})
        voice_page.choose(self.path, 9.0, {"media": 3})
        film = json.loads(self.path.read_text())
        self.assertEqual(film["voices"], [{"at": 5.0, "media": 2}, {"at": 9.0, "media": 3}])
        self.assertEqual((film["title"], film["shots"][0]["name"]), ("Hồi một", "a"))
        voice_page.choose(self.path, 9.0, None)
        voice_page.choose(self.path, 5.0, None)
        self.assertNotIn("voices", json.loads(self.path.read_text()))

    def test_other_sites_are_refused(self):
        desk = types.SimpleNamespace(path=self.path, names=["A"], kills=lambda: {"kills": []}, lines=lambda hero: [])
        server = ThreadingHTTPServer(("127.0.0.1", 0), None)
        port = server.server_address[1]
        server.RequestHandlerClass = voice_page.handler(desk, port)
        threading.Thread(target=server.serve_forever, daemon=True).start()

        def ask(path, body=None, **headers):
            try:
                with urlopen(Request(f"http://127.0.0.1:{port}{path}", body and json.dumps(body).encode(), headers)) as answer:
                    return answer.status
            except HTTPError as problem:
                problem.close()
                return problem.code
        choice = {"at": 5, "hero": "A", "event": 1, "media": 2}
        try:
            self.assertEqual([ask("/"), ask("/kills"), ask("/lines/0"), ask("/../secret")], [200, 200, 200, 404])
            self.assertEqual(ask("/choose", choice, Origin="http://other.example"), 403)
            self.assertEqual(ask("/kills", Host="other.example"), 403)
            self.assertNotIn("voices", json.loads(self.path.read_text()))
            self.assertEqual(ask("/choose", {**choice, "hero": "B"}), 400)
            self.assertEqual(ask("/choose", choice, Origin=f"http://127.0.0.1:{port}"), 200)
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(json.loads(self.path.read_text())["voices"][0]["media"], 2)


if __name__ == "__main__":
    unittest.main()
