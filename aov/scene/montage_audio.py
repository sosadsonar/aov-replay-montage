"""Audio track for a montage: the simulator's casts -> Wwise events -> WEM -> one WAV.

For every cast in the clip window, the cast's action (action_rules) lists
PlayHeroSoundTick/PlaySoundTick events (and its bullets' own sounds). Event names
resolve through the SoundBanks' HIRC (wwise_index), the WEM is read from the bank
(or fetched loose with su), decoded with ww2ogg + FFmpeg and mixed at the cast
time. The followed hero is full volume, everyone else 0.5. Times match the
GLB animation: second zero = the clip window start.
"""
import hashlib
import subprocess
import wave
from pathlib import Path

import numpy as np

from aov import paths
from aov.paths import SOUND, GAME_FILES as GAME
from aov.scene.wwise_index import Index

HERE = Path(__file__).resolve().parent
RATE = 44100
MAX_CLIP = 6.0
LOOSE_DIRS = (f"{GAME}/{paths.RESOURCES}/Sound/Android", f"{GAME}/{paths.EXTRA}/Sound_DLC/Android")


def load_index():
    index = Index()
    for bank in sorted((SOUND / "banks").rglob("*.bnk")):
        index.add_bank(bank)
    return index


def wem_data(index, media_id):
    data = index.wem_bytes(media_id)
    if data is not None:
        return data
    cache = SOUND / "loose" / f"{media_id}.wem"
    if not cache.exists():
        cache.parent.mkdir(parents=True, exist_ok=True)
        for folder in LOOSE_DIRS:
            got = subprocess.run(["su", "-c", f"cat '{folder}/{media_id}.wem'"], capture_output=True)
            if got.returncode == 0 and got.stdout[:4] == b"RIFF":
                cache.write_bytes(got.stdout)
                break
    return cache.read_bytes() if cache.exists() else None


def decode(index, media_id):
    """WEM id -> float32 stereo array at RATE (cached as .npy), or None."""
    cached = SOUND / "decoded" / f"{media_id}.npy"
    if cached.exists():
        return np.load(cached)
    data = wem_data(index, media_id)
    if data is None:
        return None
    cached.parent.mkdir(parents=True, exist_ok=True)
    wem = cached.with_suffix(".wem")
    wem.write_bytes(data)
    try:
        raw = subprocess.run([str(HERE / "wem_to_ogg.sh"), str(wem), str(cached.with_suffix(".wav"))],
                             capture_output=True)
        if raw.returncode:
            return None
        pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", str(cached.with_suffix(".wav")), "-f", "f32le",
                              "-ac", "2", "-ar", str(RATE), "-"], capture_output=True).stdout
    finally:
        wem.unlink(missing_ok=True)
        cached.with_suffix(".wav").unlink(missing_ok=True)
    audio = np.frombuffer(pcm, dtype="<f4").reshape(-1, 2)
    np.save(cached, audio)
    return audio


def build_audio(library, roster, casts, anchor, start, duration, out_path, index=None):
    """Mix the window's cast sounds into `out_path` (16-bit stereo WAV). Returns stats."""
    index = index or load_index()
    end = start + duration
    mix = np.zeros((int(duration * RATE) + RATE * 8, 2), dtype=np.float32)
    seen, missing = set(), {}
    stats = {"events": 0, "mixed": 0, "unresolved_events": 0, "undecodable": 0}
    for i, _player in enumerate(roster):
        gain = 1.0 if i == anchor else 0.5
        for time, skill_id, *_rest in casts[i]:
            if not start - 2 <= time <= end:
                continue
            spec = library.skill(skill_id)
            if spec is None:
                continue
            events = list(spec.sounds)
            for t, path in spec.bullets[:2]:
                bullet = library.action(path)
                if bullet is not None:
                    events += [(t + bt, name) for bt, name in bullet.sounds]
            for t, name in events:
                key = (i, round(time + t, 2), name)
                if key in seen:
                    continue
                seen.add(key)
                stats["events"] += 1
                found = index.event(name)
                if not found or not found["media"]:
                    stats["unresolved_events"] += 1
                    missing[name] = missing.get(name, 0) + 1
                    continue
                audio = decode(index, found["media"][0])
                if audio is None:
                    stats["undecodable"] += 1
                    continue
                at = int((time + t - start) * RATE)
                clip = audio[: int(MAX_CLIP * RATE)] * gain
                lo = max(at, 0)
                skip = lo - at
                if lo >= len(mix) or skip >= len(clip):
                    continue
                seg = clip[skip: skip + len(mix) - lo]
                mix[lo: lo + len(seg)] += seg
                stats["mixed"] += 1
    mix = mix[: int(duration * RATE)]
    peak = float(np.abs(mix).max()) or 1.0
    if peak > 0.95:                                  # soft normalise so stacked casts do not clip
        mix = np.tanh(mix / peak * 1.2) / np.tanh(1.2) * 0.95
    with wave.open(str(out_path), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(RATE)
        w.writeframes((np.clip(mix, -1, 1) * 32767).astype("<i2").tobytes())
    stats.update(path=str(out_path), seconds=round(len(mix) / RATE, 2), peak_before_limit=round(peak, 2),
                 top_missing=sorted(missing, key=missing.get, reverse=True)[:8])
    return stats
