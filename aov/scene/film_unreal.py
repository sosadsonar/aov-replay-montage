"""Render a film's shots in Unreal Engine 5 instead of Blender: light that bounces, real shadows, fog with sunbeams, a river that mirrors.

    python -m aov.scene.film film.json draft|render [shots]      with "engine": "unreal" in film.json
    python -m aov.scene.film_unreal film.json project            only makes the Unreal project, to open in the editor
    python -m aov.scene.film_unreal film.json editor|close       an editor without a window that stays: no start for every render
    python -m aov.scene.film_unreal film.json call TOOLSET TOOL '{"json": "arguments"}'      speaks to a running editor (MCP)

Blender bakes every shot (blender/bake_unreal.py), Unreal brings it in, lights it and renders it (unreal/film_in_unreal.py) without a window.
Where Unreal is: "unreal" in film.json, else AOV_UNREAL, else the newest one where it is usually installed (aov/core/machine.py).
The project lies beside the film, <film>.unreal/AovFilm.uproject. A shot's light is "unreal": {...} in the shot, over the one of the film; the names are
in LOOK of film_in_unreal.py. The project turns on Unreal's own MCP server (ModelContextProtocol, AllToolsets), so that Claude Code with Epic's plugin
unreal-engine-skills-for-claude-code can look into it and change it; "mcp": false in film.json leaves it out.
"""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import queue
import shutil
import socket
import subprocess
import sys
import time
import urllib.request

import numpy as np

from aov import paths
from aov.core import machine
from aov.scene.export_match import blender

PLUGINS = ("PythonScriptPlugin", "EditorScriptingUtilities", "SequencerScripting", "MovieRenderPipeline", "AlembicImporter", "GeometryCache")
MCP = "ModelContextProtocol", "AllToolsets"
PORT = 8765
ROOM, ROOM_DEPTH = 9, 14                  # GB of memory for each editor, measured at 1920 x 1080 with depth; on a chip without memory of its own 8 of them are pictures of Unreal
FULL = "The memory of this computer ran out while Unreal was at work. Close other programs and render again; finished shots stay."
BAKERS = 3                                # Blenders at a time; each holds up to 3.5 GB
ENGINE = """[/Script/EngineSettings.GameMapsSettings]
EditorStartupMap=/Engine/Maps/Templates/Template_Default
GameDefaultMap=/Engine/Maps/Templates/Template_Default

[/Script/Engine.RendererSettings]
r.DynamicGlobalIlluminationMethod=1
r.ReflectionMethod=1
r.Shadow.Virtual.Enable=1
r.GenerateMeshDistanceFields=True
r.Lumen.HardwareRayTracing=False
r.AntiAliasingMethod=4
r.DefaultFeature.AutoExposure=False
r.DefaultFeature.LocalExposure.HighlightContrastScale=1.0
r.DefaultFeature.LocalExposure.ShadowContrastScale=1.0
r.VolumetricFog=1

[/Script/LinuxTargetPlatform.LinuxTargetSettings]
+TargetedRHIs=SF_VULKAN_SM6

[/Script/WindowsTargetPlatform.WindowsTargetSettings]
DefaultGraphicsRHI=DefaultGraphicsRHI_DX12
+D3D12TargetedShaderFormats=PCD3D_SM6
"""
CONSOLE = {"r.VolumetricFog.GridPixelSize": 8, "r.VolumetricFog.GridSizeZ": 128, "r.VolumetricFog.HistoryWeight": .9, "r.DOF.Kernel.MaxBackgroundRadius": .05,
           "r.DOF.Kernel.MaxForegroundRadius": .05, "r.Tonemapper.Quality": 5, "r.Shadow.Virtual.ResolutionLodBiasDirectional": -.5,
           # both show what is left in memory on an Intel Arc: coloured smudges in the haze, glowing dots for a single picture
           "r.Lumen.TranslucencyVolume.Enable": 0, "r.RDG.TransientAllocator": 0}


def editor(film):
    """The folder of Unreal Engine."""
    program = machine.unreal(film.get("unreal") if isinstance(film.get("unreal"), str) else None)
    if not program:
        raise SystemExit("Unreal Engine 5 not found: set AOV_UNREAL to its folder (the one that holds Engine/)")
    return program


def make_project(film, lane=0):
    """The project beside the film; an existing one keeps what somebody changed in it. A second editor works in a copy of its own."""
    first = film["root"].with_suffix(".unreal")
    home = first.with_name(f"{first.name}{lane + 1}") if lane else first
    if lane and not home.exists() and first.exists():    # what is imported already need not be imported again
        shutil.copytree(first, home, ignore=shutil.ignore_patterns("Shots", "*.log", "*.json", "Autosaves", "Logs"))
    (home / "Config").mkdir(parents=True, exist_ok=True)
    project = home / "AovFilm.uproject"
    if not project.exists():
        version = json.loads((editor(film).parents[2] / "Build/Build.version").read_text())
        plugins = PLUGINS + (MCP if film.get("mcp", True) else ())
        project.write_text(json.dumps({"FileVersion": 3, "EngineAssociation": f"{version['MajorVersion']}.{version['MinorVersion']}",
                                       "Plugins": [{"Name": p, "Enabled": True} for p in plugins]}, indent=1))
        (home / "Config/DefaultEngine.ini").write_text(ENGINE)
        if film.get("mcp", True):
            user = home / f"Saved/Config/{machine.SETTINGS}/EditorPerProjectUserSettings.ini"
            user.parent.mkdir(parents=True, exist_ok=True)
            user.write_text(f"[/Script/ModelContextProtocolEngine.ModelContextProtocolSettings]\nbAutoStartServer=True\nServerPortNumber={PORT}\n")
            (home / ".mcp.json").write_text(json.dumps({"mcpServers": {"unreal-mcp": {"type": "http", "url": f"http://127.0.0.1:{PORT}/mcp"}}}, indent=1))
    return project


def own_pictures(stock):
    """Grain and waves that repeat without a seam."""
    import cv2
    from aov.scene.unreal_parts import normal_map
    folder = stock / "pictures"
    folder.mkdir(parents=True, exist_ok=True)
    if (folder / "t_own_mask.png").exists():
        return
    rng, n = np.random.default_rng(1), 512
    fy, fx = np.meshgrid(np.fft.fftfreq(n), np.fft.fftfreq(n), indexing="ij")
    far = np.hypot(fx, fy) * n
    cloud = lambda shape: np.real(np.fft.ifft2(np.fft.fft2(rng.standard_normal((n, n))) * shape))

    def level(x, spread=.22):
        return np.clip(.5 + spread * (x - x.mean()) / x.std(), 0, 1)
    grain = level(cloud(1 / np.maximum(far, 2) ** 1.25))
    waves = level(cloud(np.exp(-np.square((far - 9) / 7))) + .35 * cloud(np.exp(-np.square((far - 34) / 16))))
    slope = lambda h, k: np.stack([-(np.roll(h, -1, 1) - np.roll(h, 1, 1)) * k, -(np.roll(h, -1, 0) - np.roll(h, 1, 0)) * k, np.ones_like(h)], -1)

    def bumps(h, k):
        v = slope(h, k)
        return ((v / np.linalg.norm(v, axis=-1, keepdims=True) * .5 + .5) * 255).astype(np.uint8)
    for name, picture, use in (("t_own_grain", np.repeat((grain * 255).astype(np.uint8)[..., None], 3, 2), "data"), ("t_own_grain_n", bumps(grain, 9), "bump"),
                               ("t_own_water_n", bumps(waves, 12), "bump"), ("t_own_white", np.full((8, 8, 3), 255, np.uint8), "effect"),
                               ("t_own_mask", np.full((8, 8, 3), (255, 148, 0), np.uint8), "mask")):      # occlusion, roughness, metal of plain bodies
        cv2.imwrite(str(folder / f"{name}.png"), picture[..., ::-1])
        (folder / f"{name}.json").write_text(json.dumps({"use": use, "wrap": [0, 0], "point": False}))


def theme_of(film):
    """What the theme adds to every shot. A raw film carries it along: its shots are longer and have other names."""
    if "theme_looks" not in film:
        from aov.scene.film_theme import of_film
        film["theme_looks"] = of_film(film)
    return film["theme_looks"]


def order(film, shot, draft):
    """The plan bake_unreal.py gets. A draft bakes the same pictures, Unreal then shows fewer of them."""
    from aov.scene.film import plan
    out = plan(film, shot, False)
    out.update({k: shot[k] for k in ("bodies", "spark", "no_effects", "walls", "unseen") if k in shot})
    from aov.scene.film_sight import unseen
    if shot.get("sight", film.get("sight", "all")) != "all":
        from aov.scene.match_sound import open_match
        out["unseen"] = unseen(film, shot, *open_match(film["match"]))
    out["unreal"] = {**film.get("unreal_look", {}), **shot.get("unreal", {}), **theme_of(film).get(shot["name"], {})}
    return out


def stamp_of(film, shot):
    """(plan as text, its light, a word that changes when the shot has to be baked again); None without the 3D scene."""
    glb = Path(film["folder"]).expanduser() / f"{shot['clip']}.glb"
    if not glb.exists():
        return None
    text = json.dumps(order(film, shot, False), sort_keys=True)
    made = [f.stat().st_mtime for f in (glb, glb.with_suffix(".vfx") / "effects.json") if f.exists()]           # the effects can be exported again alone
    return text, json.loads(text)["unreal"], hashlib.sha1((json.dumps({k: v for k, v in json.loads(text).items() if k != "unreal"}, sort_keys=True) + str(made)).encode()).hexdigest()


def as_wished(film, shot):
    """Whether the pictures of a shot are all there and show what film.json says now."""
    folder, now = film["root"].with_suffix(".bake") / shot["name"], stamp_of(film, shot)
    if not now or not (folder / "shot.json").exists() or not (folder / "stamp").exists():
        return False
    return (folder / "stamp").read_text() == now[2] and json.loads((folder / "shot.json").read_text())["look"] == now[1] and complete(film["root"] / shot["name"], folder)


def bake(film, shots):
    """Bakes what is new or was changed; returns the folders."""
    base, stock = film["root"].with_suffix(".bake"), film["root"].with_suffix(".bake") / "stock"
    todo, found = [], {s["name"]: stamp_of(film, s) for s in shots}
    if missing := sorted({s["clip"] for s in shots if not found[s["name"]]}):
        raise SystemExit(f"no 3D scene in {film['folder']} for {', '.join(missing)}: export it first (python -m aov.scene.export_match ... --format glb)")
    own_pictures(stock)
    for shot in shots:
        glb, (text, look, stamp) = Path(film["folder"]).expanduser() / f"{shot['clip']}.glb", found[shot["name"]]
        folder = base / shot["name"]
        done = folder / "shot.json"
        if done.exists() and (folder / "stamp").exists() and (folder / "stamp").read_text() == stamp:
            ready = json.loads(done.read_text())         # only the light may have changed
            if ready["look"] != look:
                done.write_text(json.dumps({**ready, "look": look}))
            continue
        todo.append((shot, glb, folder, text, stamp))

    def one(job, with_map=False):
        shot, glb, folder, text, stamp = job
        folder.parent.mkdir(parents=True, exist_ok=True)
        plan = folder.with_suffix(".plan.json")
        plan.write_text(text)
        words = [blender(), "--background", "--factory-startup", "--python-exit-code", "1", "--python", str(paths.REPO / "blender/bake_unreal.py"), "--",
                 str(glb), str(plan), str(folder), "--stock", str(stock), *(["--map"] if with_map else [])]
        log = folder.with_suffix(".log")
        with log.open("w") as file:
            code = subprocess.run(words, stdout=file, stderr=subprocess.STDOUT).returncode
        if code:
            return f"{shot['name']}: not baked, see {log}"
        (folder / "stamp").write_text(stamp)
        print(f"baked {shot['name']}", flush=True)
        return ""
    problems = []
    if todo and not (stock / "map.glb").exists():
        problems.append(one(todo.pop(0), True))          # the map first, once, for all
    from aov.scene.film import workers
    with ThreadPoolExecutor(workers(BAKERS)) as pool:
        problems += pool.map(one, todo)
    if any(problems):
        raise SystemExit("\n".join(p for p in problems if p))
    return {s["name"]: base / s["name"] for s in shots}


def job(film, shots, folders, draft, render=True):
    """What film_in_unreal.py is told."""
    base, stock = film["root"].with_suffix(".draft") if draft else film["root"], film["root"].with_suffix(".bake") / "stock"
    materials, rows = set(), []
    for shot in shots:
        baked = json.loads((folders[shot["name"]] / "shot.json").read_text())
        materials |= {m for body in baked["bodies"].values() for m in body["materials"]}
        for file in ("effects.glb", "props.glb"):
            if (folders[shot["name"]] / file).exists():
                materials |= names_in(folders[shot["name"]] / file)
        rows.append({"name": shot["name"], "folder": str(folders[shot["name"]]), "out": str(base / shot["name"])})
    for file in ("map.glb", "grass.glb"):
        materials |= names_in(stock / file)
    size = film["size"]
    return {"stock": str(stock), "shots": rows, "size": [v // 2 for v in size] if draft else size, "samples": 2 if draft else film.get("unreal_samples", 6),
            "step": film.get("draft_step", 15) if draft else 1, "warm_up": 32, "materials": sorted(m for m in materials if m.startswith("m_")),
            "meshes": {part: len(head_of(stock / f"{part}.glb")["meshes"]) for part in ("map", "grass")},
            "render": render, "depth": not draft and any(s.get("depth") for s in shots), "console": {**CONSOLE, **film.get("console", {})}, "report": str(film["root"].with_suffix(".unreal") / "report.json")}


def head_of(glb):
    with Path(glb).open("rb") as file:
        first = file.read(20)
        return json.loads(file.read(int.from_bytes(first[12:16], "little")))


def names_in(glb):
    """The materials of a GLB, from its head alone."""
    return {m["name"] for m in head_of(glb).get("materials", ())}


def lanes(film, parts, room=ROOM):
    """How many editors at a time. While one brings in bodies the other renders; they share the graphics chip, so a third gains nothing."""
    if Editor.reach():                                   # the one that is open already does it all
        return 1
    free = machine.free_memory()
    return 1 if free is None else max(1, min(film.get("lanes", 2), int(free / room), parts))


def run(film, work, lane=0):
    """The editor without a window; it ends itself after the last picture. (-ExecutePythonScript would end it as soon as the script has
    returned, which is before the first picture.)"""
    project = make_project(film, lane)
    work = {**work, "report": str(project.parent / "report.json")}
    file = project.parent / "job.json"
    if work["render"] and not Editor.reach() and (new := unbrought(project, work)):
        run(film, {**work, "render": False}, lane)       # an editor keeps what it needed to bring things in: 19 GB with the pictures, 14 when another one draws them
        (project.parent / "brought.json").write_text(json.dumps(new))
    file.write_text(json.dumps(work, indent=1))
    Path(work["report"]).unlink(missing_ok=True)
    log = project.parent / "unreal.log"
    live = None if lane else Editor.reach()
    if live:                                             # an editor that is open already saves the start; it stays open
        file.write_text(json.dumps({**work, "stay": True}, indent=1))
        script = f"import os, unreal\nos.environ['AOV_UNREAL_JOB'] = {str(file)!r}\n" \
                 f"unreal.PythonScriptLibrary.execute_python_command({str(paths.REPO / 'unreal/film_in_unreal.py')!r})"
        live.python(script)
        while not Path(work["report"]).exists():
            time.sleep(2)
            Editor.reach(True)
        return tell(work, log)
    words = [str(editor(film)), str(project), f"-ExecCmds=py {paths.REPO / 'unreal/film_in_unreal.py'}", "-RenderOffscreen", "-unattended", "-nosplash",
             "-nosound", "-stdout", "-FullStdOutLogOutput", "-NoLiveCoding", f"-ModelContextProtocolPort={PORT + lane}"]
    with log.open("w") as text:
        code = subprocess.run(machine.apart(words), stdout=text, stderr=subprocess.STDOUT, env={**os.environ, "AOV_UNREAL_JOB": str(file)}).returncode
    if not Path(work["report"]).exists():
        raise SystemExit(FULL if machine.lacked_memory(code) else f"Unreal ended without a report, see {log}")
    tell(work, log)


def unbrought(project, work):
    """{shot: stamp} of all that is in the project when these shots are brought in as well; {} when they are there already."""
    file = project.parent / "brought.json"
    there = json.loads(file.read_text()) if file.exists() else {}
    wish = {s["name"]: (Path(s["folder"]) / "stamp").read_text() for s in work["shots"]}
    return {} if all(there.get(name) == stamp for name, stamp in wish.items()) else {**there, **wish}


def tell(work, log):
    report = json.loads(Path(work["report"]).read_text())
    for line in report["notes"]:
        print("unreal:", line)
    if not report["good"]:
        raise SystemExit(f"Unreal could not finish, see {log}")


def render(film, only, draft):
    """What film.py calls for "engine": "unreal"."""
    base = film["root"].with_suffix(".draft") if draft else film["root"]
    shots = [s for s in film["shots"] if "clip" in s and (not only or s["name"] in only)]
    folders = bake(film, shots)
    if not draft:                                        # goes on where it stopped
        shots = [s for s in shots if not complete(base / s["name"], folders[s["name"]])]
    for shot in shots:
        folder = base / shot["name"]
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
    several = 3 if draft else 1                          # shots to an editor: one that held twelve filled 30 GB
    parts = [shots[first:first + several] for first in range(0, len(shots), several)]
    free = queue.SimpleQueue()
    many = lanes(film, len(parts), ROOM_DEPTH if any(s.get("depth") for s in shots) else ROOM)
    for lane in range(many):
        make_project(film, lane)
        free.put(lane)

    def one(some):
        lane = free.get()
        try:
            run(film, job(film, some, folders, draft), lane)
        finally:
            free.put(lane)
        for shot in some if not draft else ():
            if shot.get("depth"):
                from aov.scene.film_raw import tidy
                tidy(base / shot["name"], json.loads((folders[shot["name"]] / "shot.json").read_text())["count"])
        for shot in some:                                # at once: a render that is stopped goes on after the shots that have these
            for file in folders[shot["name"]].glob("*.json"):
                if file.name != "shot.json" or shot.get("depth"):
                    shutil.copy(file, base / shot["name"] / file.name)
            if draft:
                from aov.scene.film import contact
                contact(base / shot["name"], base / f"{shot['name']}.jpg")
            print(f"done: {shot['name']}", flush=True)
    with ThreadPoolExecutor(many) as pool:
        list(pool.map(one, parts))


def complete(folder, baked):
    count = json.loads((baked / "shot.json").read_text())["count"]
    return (folder / "times.json").exists() and len(list(folder.glob("?????.png"))) == count and folder.stat().st_mtime > (baked / "shot.json").stat().st_mtime


# --- a running editor
class Editor:
    """Unreal's MCP server over HTTP: what Claude Code's unreal-mcp connection speaks."""

    def __init__(self, port=PORT):
        self.url, self.session, self.number = f"http://127.0.0.1:{port}/mcp", None, 0
        self.ask("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "aov-montage", "version": "1"}})
        self.ask("notifications/initialized", None)

    @classmethod
    def reach(cls, must=False):
        """The editor that listens now, or None; must: its end is an error."""
        with socket.socket() as line:
            line.settimeout(2)
            if line.connect_ex(("127.0.0.1", PORT)):
                if must:
                    raise SystemExit("the open editor has ended, see its log")
                return None
        return None if must else cls()

    def python(self, script):
        """Runs Python in the editor, with Epic's own tool for it."""
        return self.call("editor_toolset.toolsets.python_scripting.PythonScriptingTools", "execute_python", {"script": {"content": script, "language": "Python"}})

    def ask(self, method, params):
        body = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            self.number += 1
            body.update(id=self.number, params=params)
        head = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", **({"Mcp-Session-Id": self.session} if self.session else {})}
        with urllib.request.urlopen(urllib.request.Request(self.url, json.dumps(body).encode(), head), timeout=900) as answer:
            self.session = answer.headers.get("Mcp-Session-Id") or self.session
            text = answer.read().decode()
        rows = [line[5:] for line in text.splitlines() if line.startswith("data:")] or [text]
        found = [json.loads(r) for r in rows if r.strip()]
        return next((f for f in found if "result" in f or "error" in f), None)

    def call(self, toolset, tool, arguments):
        answer = self.ask("tools/call", {"name": "call_tool", "arguments": {"toolset_name": toolset, "tool_name": tool, "arguments": arguments}}) if toolset else \
            self.ask("tools/call", {"name": tool, "arguments": arguments})
        return answer.get("error") or "\n".join(c.get("text", f"<{c['type']}>") for c in answer["result"]["content"])


def main():
    from aov.scene.film import load
    film, what, rest = load(sys.argv[1]), sys.argv[2], sys.argv[3:]
    if what == "project":
        print(make_project(film))
    elif what == "editor":
        project = make_project(film)
        with (project.parent / "editor.log").open("w") as text:
            subprocess.Popen(machine.apart([str(editor(film)), str(project), "-RenderOffscreen", "-unattended", "-nosplash", "-nosound", "-stdout", "-FullStdOutLogOutput",
                              "-NoLiveCoding", f"-ModelContextProtocolPort={PORT}"]), stdout=text, stderr=subprocess.STDOUT, start_new_session=True)
        print("the editor starts without a window; render then uses it until: python -m aov.scene.film_unreal film.json close")
    elif what == "close":
        live = Editor.reach()
        print(live.python("import unreal\nunreal.SystemLibrary.quit_editor()") if live else "no editor is open")
    elif what == "call":
        toolset, tool = ("", rest[0]) if len(rest) == 1 or rest[0] in ("list_toolsets", "describe_toolsets", "describe_tools") else rest[:2]
        print(Editor().call(toolset, tool, json.loads(rest[-1]) if rest[-1].startswith("{") else {}))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
