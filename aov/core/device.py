"""Read-only access to the phone's game files: plain `adb shell` where that is enough, `su` where it is not.

The matches and the game's data lie in Android/data. Since Android 11 other apps cannot look in there, but adb's shell still can on most phones,
without root. What is closed to it (the library of the game's code, most of Resources) comes out of the installed app instead: installed.py. Root is only
tried when a phone refuses adb what it normally may read.

adb may see several at once: phones, emulators, one of them asleep. Every command here goes to one of them: to ANDROID_SERIAL when that is set (adb's own
variable), else to the only one that can be read, else to the only one of those that has the game.

    python -m aov.core.device            "phone: device", "phone: unauthorized", "phone: none"... a line each time that changes, until it is stopped;
                                         before it "phones: [...]", serial and name of each that can be read"""
import functools
import hashlib
import io
import json
import os
from pathlib import Path
import shlex
import shutil
import signal
import socket
import subprocess
import tarfile
import threading
import time

ON_PHONE = "ANDROID_ROOT" in os.environ
TRANSLATED = os.name == "nt"                             # adb.exe writes every "\n" as "\r\n", in the bytes of a file too (seen with 37.0.3)
START = 30                                               # s that adb gets to start its server
SETTLE = 3                                               # s that a phone gets to be let in: a server that has just started does not know it yet
PACKAGE = "com.garena.game.kgvn"
STATES = "device", "unauthorized", "authorizing", "connecting"           # what is said when there are several: the one that is nearest to being read


def _run(argv, timeout):
    try:
        return subprocess.run(argv, capture_output=True, stdin=subprocess.DEVNULL, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise OSError(f"phone did not answer within {timeout} s") from exc


@functools.cache
def _translates():
    """Whether this adb does so: the phone answers with a bare line end."""
    said = subprocess.run([*_adb(), "shell", "-T", "echo"], capture_output=True, stdin=subprocess.DEVNULL, timeout=30).stdout
    if said not in (b"\n", b"\r\n"):
        raise OSError(f"the phone answers an empty line with {said[:40]!r}")
    return said == b"\r\n"


def _bytes(out):
    """What the phone sent. Every line end got one "\r" more on the way, also one that had its own, so taking one away gives back exactly what was there."""
    return out.replace(b"\r\n", b"\n") if TRANSLATED and not ON_PHONE and b"\r\n" in out and _translates() else out


def root(command, timeout=600):
    """stdout (bytes) of a root shell command on the phone; OSError when it fails or no phone is reachable."""
    run = _run(["su", "-c", command] if ON_PHONE else [*_adb(), "shell", "-T", "su -c " + shlex.quote(command)], timeout)
    if run.returncode:
        raise OSError(f"root command failed: {run.stderr.decode(errors='replace').strip() or command}")
    return _bytes(run.stdout)


def shell(command, timeout=600):
    """stdout (bytes) of a shell command, without root if the phone allows it. A command must not hide its errors: "Permission denied" asks for root."""
    run = _run(["sh", "-c", command] if ON_PHONE else [*_adb(), "shell", "-T", command], timeout)
    if not run.returncode and b"ermission denied" not in run.stderr:
        return _bytes(run.stdout)
    said = run.stderr.decode(errors="replace").strip()
    if "no devices" in said or "unauthorized" in said or "offline" in said or said.startswith("adb: device '"):         # '...' not found
        raise OSError(f"no phone: {said.splitlines()[0]}")
    try:
        return root(command, timeout)
    except OSError as exc:
        raise OSError(f"{said or command} (and with root: {exc})") from exc


def pull(source, target):
    """Copy one file from the phone. The target appears only when it is complete."""
    data = shell(f"cat {shlex.quote(source)}")
    size = int(shell(f"stat -c %s {shlex.quote(source)}"))
    if len(data) != size:
        raise OSError(f"{source}: received {len(data)} of {size} bytes")
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    part.write_bytes(data)
    part.replace(target)
    return target


def copy(source, target):
    """Copy one large file that adb may read, such as a part of an installed app; it goes to the disk, not through memory."""
    if ON_PHONE:
        shutil.copyfile(source, target)
        return
    run = _run([*_adb(), "pull", source, str(target)], 1800)
    if run.returncode:
        raise OSError(f"{source}: {(run.stderr or run.stdout).decode(errors='replace').strip()[-300:]}")


def _batches(rows, count=400, size=200 << 20):
    batch, total = [], 0
    for row in rows:
        if batch and (len(batch) == count or total + row[1] > size):
            yield batch
            batch, total = [], 0
        batch.append(row)
        total += row[1]
    if batch:
        yield batch


def sync(source, target, names, held_only=False, log=print):
    """Bring the files and folders names (relative to source, on the phone) into target; returns the changed paths.

    Same size and time: taken as equal. Same size, other time: compared by MD5. Everything copied is checked by MD5.
    held_only refreshes what target already holds and adds nothing. Nothing is deleted here or written on the phone."""
    target, there = Path(target), f"cd {shlex.quote(source)} && "
    listing = shell(there + "find " + " ".join(map(shlex.quote, names)) + " -type f -exec stat -c '%s %Y %n' {} + || true")
    fetch, doubt = [], []
    for line in listing.decode().splitlines():
        size, stamp, name = line.split(" ", 2)
        row, local = (name, int(size), int(stamp)), target / name
        if not local.is_file():
            if not held_only:
                fetch.append(row)
        elif local.stat().st_size != row[1]:
            fetch.append(row)
        elif int(local.stat().st_mtime) != row[2]:
            doubt.append(row)

    def digests(batch):
        text = shell(there + "md5sum " + " ".join(shlex.quote(r[0]) for r in batch)).decode()
        return {name: digest for digest, name in (line.split("  ", 1) for line in text.splitlines())}

    for batch in _batches(doubt):
        sums = digests(batch)
        for name, size, stamp in batch:
            if hashlib.md5((target / name).read_bytes()).hexdigest() == sums[name]:
                os.utime(target / name, (stamp, stamp))
            else:
                fetch.append((name, size, stamp))
    done, whole = 0, sum(r[1] for r in fetch)
    for batch in _batches(fetch):
        sums = digests(batch)
        with tarfile.open(fileobj=io.BytesIO(shell(there + "tar cf - " + " ".join(shlex.quote(r[0]) for r in batch)))) as tar:
            for name, size, stamp in batch:
                data = tar.extractfile(name).read()
                if hashlib.md5(data).hexdigest() != sums[name]:
                    raise OSError(f"{name} differs from the phone")
                local = target / name
                local.parent.mkdir(parents=True, exist_ok=True)
                part = local.with_name(local.name + ".part")
                part.write_bytes(data)
                os.utime(part, (stamp, stamp))
                part.replace(local)
                done += size
        if whole > 50 << 20:
            log(f"  {done >> 20} of {whole >> 20} MB")
    return [r[0] for r in fetch]


def _server():
    """A line to adb's server, which is started when there is none. adb.exe only starts it, and gets START seconds for that: what the server says is
    read from itself, so nothing that adb.exe does with its output or with the server it has started can keep it back."""
    spec = os.environ.get("ADB_SERVER_SOCKET", "")
    host, _, port = spec[4:].rpartition(":") if spec.startswith("tcp:") else ("", "", "")
    place = (host or os.environ.get("ANDROID_ADB_SERVER_ADDRESS") or "127.0.0.1", int(port or os.environ.get("ANDROID_ADB_SERVER_PORT") or 5037))
    try:
        return socket.create_connection(place, 5)
    except OSError:
        try:
            subprocess.run(["adb", "start-server"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=START)
        except subprocess.TimeoutExpired:
            pass                                         # the server may be there all the same
        return socket.create_connection(place, 5)


def _take(line, count):
    out = b""
    while len(out) < count:
        if not (part := line.recv(count - len(out))):
            raise OSError("adb's server has ended")
        out += part
    return out


def _phones(line, patience=None):
    """The rows "<serial>\t<state>" of all phones, now and at every change; TimeoutError when none comes for patience seconds."""
    line.sendall(b"0012host:track-devices")              # each message has its length before it, in hex
    if _take(line, 4) != b"OKAY":
        raise OSError("this is not adb's server")
    line.settimeout(patience)                            # the next change may be hours away
    while True:
        yield _take(line, int(_take(line, 4), 16)).decode(errors="replace").splitlines()


def _about(serial):
    """(the number the phone was made with, its model, whether it has the game)"""
    try:
        said = _run(["adb", "-s", serial, "shell", "-T", f"getprop ro.serialno; getprop ro.product.model; pm path {PACKAGE} 2>&1"], 10).stdout
    except OSError:
        return "", "", False
    own, model, *game = [*said.decode(errors="replace").splitlines(), "", ""]
    return own, model, any(game)                         # one that is still starting answers with an error: it may have the game


def _usable(rows):
    """[{"serial", "name"}] of the phones to read from: those that have the game, or all when none has it. A single one is not asked anything."""
    serials = [serial for serial, _, state in (row.partition("\t") for row in rows) if state == "device"]
    if len(serials) < 2:
        return [{"serial": s, "name": s} for s in serials]
    about = {s: _about(s) for s in serials}
    serials = [s for s in serials if about[s][0] == s or about[s][0] not in serials]         # by cable and by Wi-Fi at once: the cable
    serials = [s for s in serials if about[s][2]] or serials
    names = [about[s][1] for s in serials]
    return [{"serial": s, "name": n if n and names.count(n) == 1 else f"{n} {s}".strip()} for s, n in zip(serials, names)]


@functools.cache
def _adb():
    """The beginning of every command to the phone. adb alone refuses to choose, and counts those that are offline too."""
    if os.environ.get("ANDROID_SERIAL"):
        return ("adb",)                                  # it reads that itself
    rows, end = None, time.monotonic() + SETTLE
    try:
        with _server() as line:
            for rows in _phones(line, SETTLE):
                if any(row.endswith("\tdevice") for row in rows) or time.monotonic() > end:
                    break
    except (OSError, ValueError):
        if rows is None:
            return ("adb",)                              # which says what is wrong
    found = _usable(rows)
    if not found:
        raise OSError("no phone: " + (", ".join(row.replace("\t", " is ") for row in rows) or "adb sees none"))
    if len(found) > 1:
        raise OSError("several phones, set ANDROID_SERIAL to one of: " + ", ".join(f"{p['serial']} ({p['name']})" for p in found))
    return "adb", "-s", found[0]["serial"]


def _there(row):
    """Whether a row stands for something that is there. adb looks for emulators by itself and goes on listing a door behind which none answers, and an
    address it was once told: "offline" says nothing there, while a phone on a cable that is offline is at least plugged in."""
    serial, _, state = row.partition("\t")
    return state not in ("offline", "connecting") or not (serial.startswith("emulator-") or ":" in serial)


def watch(wait=3):
    """(adb's word for the phone, those that can be read as _usable says), now and at every change of that: "device" can be read, "unauthorized" waits for a
    tap on its screen, "" is none. An emulator that is offline is none either, and no change when it comes and goes beside a phone.

    adb's server pushes the changes, nothing is asked again and again. Without adb, or when the server ends, it is tried again after wait seconds."""
    if ON_PHONE:
        yield "device", []
        return
    last = None
    while True:
        try:
            with _server() as line:
                for rows in _phones(line):
                    states = [row.partition("\t")[2] for row in rows if _there(row)]
                    now = next((s for s in STATES if s in states), states[0] if states else ""), [r for r in rows if r.endswith("\tdevice")]
                    if now != last:                      # another phone that can be read counts as a change too
                        last = now
                        yield now[0], _usable(rows)
        except (OSError, ValueError):
            pass
        if last != ("", []):
            last = "", []
            yield last
        time.sleep(wait)


def leave_with(parent, wait=2):
    """Ends this program and its adb when the one that started it is gone: a window that crashed cannot stop what it has started."""
    if os.name == "nt":
        from aov.core import machine
        machine.wait_for_end(parent)
        machine.end_tree(os.getpid())
    while os.getppid() == parent and os.name != "nt":
        time.sleep(wait)
    if os.name == "posix" and os.getpgrp() == os.getpid():        # the window gives every command a group of its own
        os.killpg(0, signal.SIGKILL)
    os._exit(0)


if __name__ == "__main__":
    threading.Thread(target=leave_with, args=[os.getppid()], daemon=True).start()
    for state, phones in watch():
        print("phones: " + json.dumps(phones), flush=True)
        print(f"phone: {state or 'none'}", flush=True)
