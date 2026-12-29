"""Unpacks Oodle, the compression of the files inside the game's app, with the decoder of powzix/ooz (GPL-3.0-or-later, aov/native/ooz).

    python -m aov.core.ooz            builds the decoder when it is not there, says where it lies and tries it

A packaged copy brings it. From the source it is built once, on first use, with the C++ compiler of the computer (c++, clang++ or g++), into the tools of the lab.
Only for files of the game's own app, whose sums are compared afterwards: the decoder is not made for input that wants to do harm.
"""
import ctypes
import functools
from pathlib import Path
import shutil
import subprocess

from aov import paths
from aov.core import machine

SOURCE = Path(__file__).resolve().parent.parent / "native" / "ooz"
NAME = {"Windows": "ooz.dll", "Darwin": "libooz.dylib"}.get(machine.SYSTEM, "libooz.so")
SPARE = 64                                               # the decoder writes past the end


def build(target, *more):
    """Compiles the decoder into the file target."""
    compiler = next(filter(None, map(shutil.which, ("c++", "clang++", "g++"))), None)
    if not compiler:
        raise OSError("the decoder for the game's files has to be built once and there is no C++ compiler here (c++, clang++ or g++). The packaged app brings the decoder")
    target.parent.mkdir(parents=True, exist_ok=True)
    half = target.with_name("half-" + target.name)
    whole = {"Windows": ["-static"], "Linux": ["-static-libgcc", "-static-libstdc++"]}.get(machine.SYSTEM, [])      # nothing of the compiler is needed later
    done = subprocess.run([compiler, "-O2", "-w", "-fno-strict-aliasing", "-shared", "-fPIC", *more, str(SOURCE / "kraken.cpp"), *whole, "-o", str(half)], capture_output=True, text=True)
    if done.returncode:
        raise OSError(f"the decoder does not build: {done.stderr.strip()[-600:]}")
    half.replace(target)
    return target


def place():
    """The library: beside its source in a packaged copy, else in the lab, built when it is missing or older than its source."""
    packed, own = SOURCE / NAME, paths.TOOLS / "ooz" / NAME
    if packed.is_file():
        return packed
    if own.is_file() and own.stat().st_mtime >= max(f.stat().st_mtime for f in SOURCE.iterdir()):
        return own
    return build(own)


@functools.cache
def _decoder():
    call = ctypes.CDLL(str(place())).ooz_decompress
    call.restype, call.argtypes = ctypes.c_int, [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]
    return call


def unpack(data, size):
    """The size bytes that data holds."""
    out = ctypes.create_string_buffer(size + SPARE)
    if _decoder()(data, len(data), out, size) != size:
        raise ValueError("this Oodle block does not unpack")
    return ctypes.string_at(out, size)


def check():
    """The decoder against a text that Epic's own packer has packed (Leviathan, as in the game)."""
    import base64
    packed = base64.b64decode(
          "jAwAAhiIAhYwIGtpbGxzLAAAKwkMCwoZHhofGB8MFSIaGxAVKBEoEx8BED0VFDIZIhs8NRMMDwUQMR08EB8QA4gAbRgY1V1/KSypPwh2zUu5IZD9BwQZvhWFJNMfAYdtsAgRvo3yO9MLa+5V"
          "ZgtPY+nsep7aQPcvmyUyfu+X/X08SxQJDdOUn/tbxmzxc5zB4ODm7vhM9s0fiqlVJqTvj8ZyDcw/Dk08XN5VHM0ueXogBTAAt5F4TIt+IqpehnEOtZ3xgABxIgwANwDnc52f87oOstiz6kAS"
          "ATqyYlYuZJGbgWSN3A2hs3t6ZnpiBr07u5JC2kCWh4HI9KxiSwDw/L4B5//9isfntoVJN4zY6lk5YznpnmJslQmFsOkAGd0qQGAsmJu9K8EUZbvaNivKDVV0NRHndR03Pj8rMSBpWwwOynbZ"
          "2iUWtdlneUQ1kx2rZyQIkPYu7OAiCFO6sxDdMVTEuyj0G+/PP3f78SAEVACQka1CDWLOq71MlMasZjKYo2Y8zGpvIIK24BsQOBxQWAGGIQD/yd89CfRIkpy6ofAct32PsAGvvVU9GQW6ByhA"
          "Q9NjdgHgPGTPASz6QMFmK/yqJMlAXaOStJcqRylmVylWdwbBLAKu+2VXydFjOj9VeJ2Zmq1x6P22fi6qsb5iizOYeGvST2sz5T95g729D4N0ERAaK2jnOxA4NZhjKROAoB+GQlzT+cQqPziT"
          "mKg=")
    text = b"".join(b"%d kills, %d towers and %d minutes. " % (k * k % 17, k * 7 % 11, k) for k in range(120))
    if unpack(packed, len(text)) != text:
        raise ValueError("the decoder for the game's files gives something else than it should")


if __name__ == "__main__":
    print(place())
    check()
    print("works")
