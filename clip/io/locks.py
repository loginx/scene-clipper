import contextlib
import fcntl
import os


@contextlib.contextmanager
def exclusive_lock(path, wait):
    with open(path, "w") as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if not wait:
                yield False
                return
            print(wait, flush=True)
            fcntl.flock(lk, fcntl.LOCK_EX)
        yield True


def encode_slot():
    from clip import settings
    os.makedirs(settings.WORK, exist_ok=True)
    return exclusive_lock(f"{settings.WORK}/.encode.lock", "another share-clip encode is running; waiting for it ...")
