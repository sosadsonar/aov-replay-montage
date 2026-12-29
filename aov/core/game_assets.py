"""Locate and cache read-only copies of AoV game files.

Game data lives under /sdcard/Android/data/com.garena.game.kgvn/files. adb may read
Extra there; Resources is closed to it and comes whole with aov.update (installed.py).
AssetStore keeps a local mirror with the same relative layout (for example input/bundles/Extra/2022.V3/assetbundle/...). When
a file is missing locally and a game root is configured, it is copied once
(device.py: su on the phone, adb from a PC). The game files are never modified.
"""
import functools
import json
import os
from pathlib import Path
import shlex

from aov import paths
from aov.core import device

GAME_ROOT = paths.GAME_FILES
# Asset bundles and per-hero packages exist under both resource roots.
RESOURCE_ROOTS = (paths.EXTRA, paths.RESOURCES)
PACK_LIST = "assetbundle/resourcepackerinfosetall.assetbundle"


class AssetStore:
    def __init__(self, local_root, game_root=GAME_ROOT, fetch=True):
        self.local_root = Path(local_root)
        # aov.update keeps the small files of every hero (tables, actions) in battle-data: they need no copy and no phone
        self.roots = [self.local_root] + ([paths.INPUT / "battle-data"] if self.local_root == paths.BUNDLES else [])
        self.game_root = game_root
        self.fetch = fetch and game_root is not None
        self._listings = {}
        self._bundles = {}
        self._offers = self._packs = None

    def _copy(self, relative):
        return device.pull(f"{self.game_root}/{relative}", self.local_root / relative)

    def listdir(self, relative_dir):
        """Names in a game directory (device listing when available, else local)."""
        if relative_dir not in self._listings:
            names = set()
            if self.fetch:
                try:
                    out = device.shell(f"ls {shlex.quote(self.game_root + '/' + relative_dir)} || true").decode()
                    names.update(out.split())
                except OSError:
                    pass
            for root in self.roots:
                if (root / relative_dir).is_dir():
                    names.update(p.name for p in (root / relative_dir).iterdir())
            self._listings[relative_dir] = sorted(names)
        return self._listings[relative_dir]

    def exists(self, relative):
        path = Path(relative)
        return path.name in self.listdir(str(path.parent))

    def path(self, relative):
        """Local path of a file given relative to the game root."""
        for root in self.roots:
            if (root / relative).is_file():
                return root / relative
        if self.fetch and self.exists(relative):
            return self._copy(relative)
        raise FileNotFoundError(f"{relative} is not in the local mirror or the game directory")

    def resource(self, relative):
        """Resolve a path such as assetbundle/battle/... under either resource root."""
        for root in RESOURCE_ROOTS:
            candidate = f"{root}/{relative}"
            if any((r / candidate).is_file() for r in self.roots) or (self.fetch and self.exists(candidate)):
                return self.path(candidate)
        raise FileNotFoundError(f"{relative} is not under {' or '.join(RESOURCE_ROOTS)}")

    def find_resources(self, relative_dir, predicate):
        """Relative paths (under either root) in a directory whose names match."""
        rows = []
        for root in RESOURCE_ROOTS:
            for name in self.listdir(f"{root}/{relative_dir}"):
                if predicate(name):
                    rows.append(f"{relative_dir}/{name}")
        return sorted(set(rows))

    def assets(self, relatives):
        """{bundle: {path hash: path id}} of what bundles offer by name, remembered on disk; {bundle: message} of bad ones."""
        from aov.scene.unity_montage_models import bundle_assets
        cache = paths.OUT / "cache" / "bundle-assets.json"
        if self._offers is None:
            self._offers = json.loads(cache.read_text()) if cache.exists() else {}
        found, bad, changed = {}, {}, False
        for relative in relatives:
            try:
                stat = self.resource(relative).stat()
                stamp = [stat.st_size, stat.st_mtime_ns]
                known = self._offers.get(relative)
                if known is None or known[0] != stamp:
                    known = self._offers[relative] = [stamp, {str(k): v for k, v in bundle_assets(self.bundle(relative)[0]).items()}]
                    changed = True
                found[relative] = {int(k): v for k, v in known[1].items()}
            except (ValueError, OSError, IndexError) as exc:
                bad[relative] = str(exc)[:100]
        if changed:
            cache.parent.mkdir(parents=True, exist_ok=True)
            part = cache.with_suffix(f".{os.getpid()}.part")
            part.write_text(json.dumps(self._offers))
            part.replace(cache)
        return found, bad

    def where(self, key):
        """The bundle that holds the resource with this path hash, from the game's own list of everything; None if there is none."""
        if self._packs is None:
            self._packs = {}
            try:
                environment = self.bundle(PACK_LIST)[0]
            except (OSError, ValueError):                 # not copied and no phone: only the bundles at hand are known
                return None
            for entry in environment.objects:
                if entry.type.name == "MonoBehaviour":
                    for pack in entry.read_typetree().get("AllResourcePackInfo", ()):
                        if pack["PathInIFS"].startswith("assetbundle/"):
                            for resource in pack["ResourceInfos"]:
                                if not resource["Extension"]:
                                    self._packs.setdefault(resource["HashCode"] & 0xffffffff, pack["PathInIFS"])
        return self._packs.get(key)

    def bundle(self, relative):
        """Unpacked (UnityPy environment, resource tail) for an asset bundle path."""
        if relative not in self._bundles:
            from aov.scene.unity_montage_models import unpack_bundle
            self._bundles[relative] = unpack_bundle(self.resource(relative))
        return self._bundles[relative]


@functools.lru_cache(maxsize=1)
def shared_store(local_root, fetch):
    """The store of this process: bundles once opened serve every clip that is built after."""
    return AssetStore(local_root, fetch=fetch)
