"""Read-only root access to the phone's game files: `su` in Termux on the phone, `adb shell su` from a PC."""
import hashlib
import io
import os
from pathlib import Path
import shlex
import subprocess
import tarfile

ON_PHONE = "ANDROID_ROOT" in os.environ


def root(command, timeout=600):
    """stdout (bytes) of a root shell command on the phone; OSError when it fails or no phone is reachable."""
    argv = ["su", "-c", command] if ON_PHONE else ["adb", "shell", "-T", "su -c " + shlex.quote(command)]
    try:
        run = subprocess.run(argv, capture_output=True, stdin=subprocess.DEVNULL, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise OSError(f"phone did not answer within {timeout} s") from exc
    if run.returncode:
        raise OSError(f"root command failed: {run.stderr.decode(errors='replace').strip() or command}")
    return run.stdout


def pull(source, target):
    """Copy one file from the phone. The target appears only when it is complete."""
    data = root(f"cat {shlex.quote(source)}")
    size = int(root(f"stat -c %s {shlex.quote(source)}"))
    if len(data) != size:
        raise OSError(f"{source}: received {len(data)} of {size} bytes")
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    part.write_bytes(data)
    part.replace(target)
    return target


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
    listing = root(there + "find " + " ".join(map(shlex.quote, names)) + " -type f -exec stat -c '%s %Y %n' {} + 2>/dev/null || true")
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
        text = root(there + "md5sum " + " ".join(shlex.quote(r[0]) for r in batch)).decode()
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
        with tarfile.open(fileobj=io.BytesIO(root(there + "tar cf - " + " ".join(shlex.quote(r[0]) for r in batch)))) as tar:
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
