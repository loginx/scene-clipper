"""Offline contract checks for the player and gallery."""
import json
from pathlib import Path
import sys

import jsonschema


def validate(name, record):
    path = Path(__file__).with_name("schemas") / (name + ".json")
    jsonschema.validate(record, json.loads(path.read_text()))


if __name__ == "__main__":
    validate(sys.argv[1], json.load(sys.stdin))
