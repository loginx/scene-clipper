"""Map logical media paths to the local working directories."""
import re
from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class MediaRunner:
    execute: Callable

    def run(self, *args, mounts=(), cwd=None, check=True, text=True):
        # The library already has its container path. Map the per-job mounts in
        # file arguments and filter options. Leave media names and URLs intact.
        paths = {}
        for mount in mounts:
            source, target, *_ = mount.split(":")
            if target in ("/in", "/out", "/fonts"):
                paths[target] = source

        def local(arg):
            if arg.startswith(("http://", "https://")):
                return arg
            return re.sub(r"(^|=)(/in|/out|/fonts)(?=/|:|$)",
                          lambda m: m[1] + paths.get(m[2], m[2]), arg)

        return self.execute(*map(local, args), cwd=paths.get(cwd, cwd), check=check, text=text)
