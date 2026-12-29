"""A project of the app: one file <name>.aovm that holds everything that was chosen for a film.

It is the film.json of the commands under a name of its own, with a word about its format in front, so every command takes either. Pictures, light
pictures and scenes lie beside it in folders of the same name (<name>.pictures, <name>.light ...). The replay, the exported scenes, music and videos are only named by their paths.
"""
ENDING = ".aovm"
APP, VERSION = "aov-montage", 1           # a higher version: an app of today could not read it any more


def stamped(film):
    """The film with the mark of a project; a film that was carried on keeps everything else."""
    return {"project": {"app": APP, "version": VERSION}, **{k: v for k, v in film.items() if k != "project"}}


def problem(film):
    """"" when this app can open it, else "no-project" or "newer"."""
    if not isinstance(film, dict) or ("shots" not in film and "scenes" not in film):
        return "no-project"
    mark = film.get("project")                # a film.json from before has none
    return "newer" if isinstance(mark, dict) and mark.get("version", 1) > VERSION else ""
