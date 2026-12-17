import os
from pathlib import Path


def write_atomic(path, text):
    tmp = Path(f"{path}.tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


class Store:
    def __init__(self, pub, copy):
        self.pub = Path(pub)
        self.copy = copy

    def put(self, local, name):
        """Keep incomplete files hidden from the player until the rename."""
        self.pub.mkdir(parents=True, exist_ok=True)
        temp = self.pub / ("." + name + ".tmp")
        self.copy("cp", str(local), str(temp))
        os.replace(temp, self.pub / name)
