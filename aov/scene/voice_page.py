"""Choose what a hero says at a kill: a page on this PC to listen to the lines and pick one.

    python -m aov.scene.voice_page film.json [--port 8770] [--no-browser]

The page lists the kills of the match, those inside the film first, and all lines of the hero who kills (his own voice and that of the skin he wears).
A choice goes into film.json at once: "voices": [{"at": 806.7, "hero": "Errol", "event": 123, "media": 456, "late": .15, "gain": 1}]. film_post.py then
puts the line there and leaves the game's announcer and voices of that moment out. Only this PC can reach the page. Lines the game's tables name show that
name, the others their number.
"""
import argparse
import functools
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import re
import threading
import wave
import webbrowser

import numpy as np

from aov import paths
from aov.scene.match_sound import RATE, load_index, open_match, samples

PAGE = Path(__file__).with_suffix(".html")
LOCK = threading.Lock()


# --- the lines of a hero
@functools.lru_cache(maxsize=1)
def event_names():
    """{event id: name}: every word of the decoded tables that hashes to an event. Takes a while once, then it is kept."""
    import zipfile
    from aov.scene.wwise_index import fnv1
    index, kept = load_index(), paths.OUT / "cache/voice-names.json"
    zips = [z for z in (paths.DECODED_ZIP, paths.SMALL_ZIP) if z.exists()]
    stamp = [[z.name, z.stat().st_size] for z in zips]
    if kept.exists() and (found := json.loads(kept.read_text()))["stamp"] == stamp:
        return {int(k): v for k, v in found["names"].items()}
    events = {i for i, bank in index.bank_of.items() if index.objs[i][0] == 4 and ("_VO" in bank or "Voice" in bank)}
    word, names = re.compile(rb"[A-Za-z][A-Za-z0-9_]{3,90}"), {}
    for file in zips:
        archive = zipfile.ZipFile(file)
        for entry in archive.namelist():
            if entry.endswith("/") or "sound" not in entry.lower() and "databin" not in entry.lower():
                continue
            for text in set(word.findall(archive.read(entry))):
                for guess in (text, text[1:]):           # a length byte may stand before it
                    number = fnv1(guess.decode())
                    if number in events:
                        names[number] = guess.decode()
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_text(json.dumps({"stamp": stamp, "names": names}))
    return names


def bank_word(track, i, index):
    """How the sound banks call a hero ("Hero_YaYa"), read from the sounds the match raised for this one."""
    from collections import Counter
    from aov.scene.wwise_index import fnv1
    key, found = next(k for k, v in track.index.items() if v == i), Counter()
    for row in track.record["events"]["rows"]:
        if "Sound" in row["kind"] and row["actors"].get("self") == key:
            name = track.statics[row["data"]].get("eventName")
            bank = index.bank_of.get(fnv1(name), "") if name else ""
            head = re.match(r"(Hero_[A-Za-z0-9]+?)(?:_Skin|_SFX|_VO|_Show|\.)", bank)
            if head:
                found[head.group(1)] += 1
    return found.most_common(1)[0][0] if found else None


def takes(index, event):
    """[media id] of everything an event may play."""
    out = []
    for k in range(16):
        for _, _, media in index.start(event, lambda node, count, weights: k % count) or ():
            if media not in out:
                out.append(media)
    return out


def lines(track, roster, i, index, names):
    """[{"event", "name", "media": [...], "skin": bool}] of a hero, named ones first, kill lines before all."""
    word, skin = bank_word(track, i, index), str(roster[i]["heroId"]) + f"{roster[i]['skinId']:02d}"
    if word is None:
        return []
    out = []
    for event, bank in index.bank_of.items():
        if index.objs[event][0] != 4 or not re.match(rf"{word}(_Skin_?{skin})?_VO\.bnk$", bank):
            continue
        media = [m for m in takes(index, event) if index.wem_bytes(m) is not None or m in index.loose]
        if media:
            out.append({"event": event, "name": names.get(event), "media": media, "skin": "_Skin" in bank})
    fits = "kill", "taunt|tiaoxin|chaofeng|laugh", "win|victory|shengli"            # tiaoxin, chaofeng: to provoke; shengli: victory
    rank = lambda r: (next((k for k, word in enumerate(fits) if re.search(word, r["name"] or "", re.I)), len(fits)), r["name"] is None, r["name"] or "", r["event"])
    return sorted(out, key=rank)


def audio(line):
    """The samples of a chosen line, as loud as the others."""
    sound = samples(load_index(), line["media"])
    if sound is None:
        raise SystemExit(f"the line {line['media']} cannot be decoded")
    loud = float(np.sqrt(np.mean(sound[np.abs(sound).max(1) > .01] ** 2))) if np.abs(sound).max() > .01 else 1.0
    return (sound * min(.16 / loud, .9 / max(float(np.abs(sound).max()), 1e-6))).astype(np.float32)


def wav(sound):
    file = io.BytesIO()
    with wave.open(file, "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes((np.clip(sound, -1, 1) * 32767).astype("<i2").tobytes())
    return file.getvalue()


# --- the film's file
def choose(path, at, choice):
    """Writes, or with None takes away, the voice of a kill; everything else in the file stays."""
    with LOCK:
        film = json.loads(Path(path).read_text(encoding="utf-8"))
        rest = [v for v in film.get("voices", ()) if abs(v["at"] - at) > .05]
        film["voices"] = sorted(rest + ([{"at": at, **choice}] if choice else []), key=lambda v: v["at"])
        if not film["voices"]:
            del film["voices"]
        half = Path(path).with_suffix(".part")
        half.write_text(json.dumps(film, ensure_ascii=False, indent=1), encoding="utf-8")
        half.replace(path)
        return film.get("voices", [])


class Desk:
    """What the page asks for."""

    def __init__(self, path):
        from aov.scene.health_bars import hero_names
        self.path, self.index, self.kept = Path(path), load_index(), {}
        film = json.loads(self.path.read_text(encoding="utf-8"))
        self.track, self.roster = open_match(film["match"])
        self.names = hero_names(self.roster)

    def kills(self):
        film = json.loads(self.path.read_text(encoding="utf-8"))
        spans = [(s["name"], *s["span"]) for s in film["shots"] if "span" in s]
        rows = [{"at": round(at, 2), "killer": self.names[k], "victim": self.names[v], "scene": next((n for n, a, b in spans if a <= at <= b), None)}
                for at, k, v in self.track.kills() if k is not None]
        return {"film": film.get("title", self.path.name), "kills": sorted(rows, key=lambda r: (r["scene"] is None, r["at"])), "voices": film.get("voices", [])}

    def lines(self, hero):
        with LOCK:
            if hero not in self.kept:
                self.kept[hero] = lines(self.track, self.roster, self.names.index(hero), self.index, event_names())
        return self.kept[hero]


def handler(desk, port):
    class Answer(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def send(self, code, kind, data):
            self.send_response(code)
            for key, value in (("Content-Type", kind), ("Content-Length", str(len(data))), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
                               ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; media-src 'self'")):
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(data)

        def known(self):
            """Only this page of this PC: other web sites must not write into the film."""
            hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
            origin = self.headers.get("Origin")
            return self.headers.get("Host") in hosts and (origin is None or origin.removeprefix("http://") in hosts)

        def answer(self, make):
            if not self.known():
                return self.send(403, "text/plain", b"no")
            try:
                kind, data = make()
                self.send(200, kind, data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode())
            except (KeyError, ValueError, TypeError, IndexError, SystemExit) as problem:
                self.send(400, "application/json", json.dumps({"error": str(problem)}).encode())

        def do_GET(self):
            path = self.path
            if path == "/":
                return self.answer(lambda: ("text/html; charset=utf-8", PAGE.read_bytes()))
            if path == "/kills":
                return self.answer(lambda: ("application/json", desk.kills()))
            if match := re.fullmatch(r"/lines/(\d+)", path):
                return self.answer(lambda: ("application/json", desk.lines(desk.names[int(match[1])])))
            if path == "/heroes":
                return self.answer(lambda: ("application/json", desk.names))
            if match := re.fullmatch(r"/audio/(\d+)", path):
                return self.answer(lambda: ("audio/wav", wav(audio({"media": int(match[1])}))))
            self.send(404, "text/plain", b"nothing here")

        def do_POST(self):
            def make():
                asked = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 10000)))
                at, choice = float(asked["at"]), None
                if asked.get("media"):
                    if asked["hero"] not in desk.names:
                        raise ValueError("nobody of that name")
                    choice = {"hero": asked["hero"], "event": int(asked["event"]), "media": int(asked["media"]),
                              "late": min(max(float(asked.get("late", .15)), -1), 5), "gain": min(max(float(asked.get("gain", 1)), 0), 3)}
                return "application/json", choose(desk.path, at, choice)
            if self.path == "/choose":
                return self.answer(make)
            self.send(404, "text/plain", b"nothing here")
    return Answer


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("film", type=Path)
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    desk = Desk(args.film)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler(desk, args.port))
    print(f"http://127.0.0.1:{args.port}/   (Ctrl + C ends it)", flush=True)
    if not args.no_browser:
        webbrowser.open(f"http://127.0.0.1:{args.port}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
