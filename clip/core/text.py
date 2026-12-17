import re


def secs(t):
    if t is None: return None
    parts = [float(x) for x in str(t).split(":")]
    return sum(p * 60 ** i for i, p in enumerate(reversed(parts)))


def hms(t):
    h, rem = divmod(max(0.0, t), 3600); m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}" if h else f"{int(m)}:{s:05.2f}"


def even(x):
    return max(2, int(round(x / 2)) * 2)


def norm(s):
    return " ".join(re.sub(r"[\W_]+", " ", re.sub(r"['’`]", "", (s or "").lower())).split())
