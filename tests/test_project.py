"""The project file: what it is called, what is refused, and that older films still open."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from aov.scene.project import VERSION, problem, stamped


class ProjectTests(unittest.TestCase):
    def test_the_mark_stands_in_front_and_nothing_is_lost(self):
        film = {"title": "t", "shots": [], "anything": 1}
        self.assertEqual(list(stamped(film)), ["project", "title", "shots", "anything"])
        self.assertEqual(stamped(stamped(film)), stamped(film))

    def test_what_can_be_opened(self):
        self.assertEqual(problem(stamped({"shots": []})), "")
        self.assertEqual(problem({"shots": []}), "")                     # a film.json from before
        self.assertEqual(problem({"project": {"version": VERSION + 1}, "shots": []}), "newer")
        for wrong in ({}, [], {"clips": []}):
            self.assertEqual(problem(wrong), "no-project")


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "needs PySide6")
class WorkTests(unittest.TestCase):
    def test_fights_tell_when_somebody_fell_not_when_the_clip_begins(self):
        from aov.studio import work as place
        with tempfile.TemporaryDirectory() as folder:
            home, films = place.HOME, place.FILMS
            self.addCleanup(lambda: (setattr(place, "HOME", home), setattr(place, "FILMS", films)))
            place.HOME, place.FILMS = Path(folder) / "home", Path(folder) / "films"
            for name in ("old/film.json", "new/new.aovm"):
                (place.FILMS / name).parent.mkdir(parents=True)
                (place.FILMS / name).write_text(json.dumps({"title": name, "shots": []}))
            work = place.Work()
            self.assertEqual({f["title"] for f in work.films}, {"old/film.json", "new/new.aovm"})
            kill = lambda at, by, who: {"at": at, "by": by, "who": who, "place": [0, 0]}
            work._match = "1"
            fight = {"start": 13.0, "end": 28.0, "kind": "small", "people": [1, 3], "who": [0, 1, 2, 3], "main": 0, "score": [2, 1], "ready": False, "multi": {"by": 0, "count": 2, "from": 21.0, "to": 25.0}, "blows": []}
            calm = {**fight, "number": 2, "score": [0, 0], "multi": None, "kills": [], "blows": [kill(5.0, 0, 1)]}
            work.told["1"] = {"heroes": [{"name": n, "skin": 0, "camp": c} for n, c in zip("ABCD", (1, 2, 2, 2))], "length": 60.0, "kills": [], "fights": [
                {**fight, "number": 1, "kills": [kill(20.0, 2, 0), kill(21.0, 0, 2), kill(25.0, 0, 3)]}, calm]}
            first, second = work.get_fights()                            # in the order of time, whatever their numbers are
            self.assertEqual((first["n"], first["at"], first["kills"], first["killer"]["name"], first["fallen"], first["more"]), (2, 5.0, [], "A", [], 0))
            self.assertEqual((second["at"], [k["at"] for k in second["kills"]], [k["count"] for k in second["kills"]]), (20.0, [20.0, 21.0, 25.0], [0, 1, 2]))
            self.assertEqual(([k["ours"] for k in second["kills"]], second["more"], work.bouts("1")), ([False, True, True], 1, [[20.0, 2, 1]]))


if __name__ == "__main__":
    unittest.main()
