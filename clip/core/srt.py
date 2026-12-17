import re


EN_WORDS = set("the a an and to of you i it is that in what we he she they me my your this be was for on not are have do "
                "no yes just with but so all get know like okay oh well don't i'm it's can there here go".split())


def looks_english(text):
    """True when >= 20 % of the words are common English words."""
    words = re.findall(r"[a-z']+", re.sub(r"<[^>]+>|\{[^}]*\}|\d+:\d+:\d+[,.]\d+", " ", text.lower()))
    return not words or sum(w in EN_WORDS for w in words) / len(words) >= 0.2


CUE = re.compile(r"(\d+):(\d\d):(\d\d)[,.](\d{1,3})\s*-->\s*(\d+):(\d\d):(\d\d)[,.](\d{1,3})")


def parse_srt(text):
    """[(start, end, raw text with line breaks)] sorted by start."""
    cues = []
    for block in re.split(r"\n\s*\n", text.replace("\r", "").lstrip("﻿")):
        lines = block.strip().split("\n")
        for i, line in enumerate(lines):
            m = CUE.search(line)
            if m:
                g = m.groups()
                t0 = int(g[0]) * 3600 + int(g[1]) * 60 + int(g[2]) + int(g[3].ljust(3, "0")) / 1000
                t1 = int(g[4]) * 3600 + int(g[5]) * 60 + int(g[6]) + int(g[7].ljust(3, "0")) / 1000
                body = "\n".join(lines[i + 1:]).strip()
                if body:
                    cues.append((t0, t1, body))
                break
    return sorted(cues)


def clean(raw):
    return " / ".join(x.strip() for x in re.sub(r"<[^>]+>|\{[^}]*\}", "", raw).split("\n") if x.strip())


def format_srt(cues):
    stamp = lambda t: f"{int(t // 3600):02d}:{int(t % 3600 // 60):02d}:{int(t % 60):02d},{int(round(t % 1 * 1000)) % 1000:03d}"
    return "".join(f"{i}\n{stamp(a)} --> {stamp(b)}\n{t}\n\n" for i, (a, b, t) in enumerate(cues, 1))


def spoken(raw):
    """A cue's spoken lines: no tags, [sound]/(sound) labels, music notes or SPEAKER: labels."""
    out = []
    for x in re.sub(r"<[^>]+>|\{[^}]*\}", "", raw).split("\n"):
        x = re.sub(r"\[[^\]]*\]|\([^)]*\)|[♪#]", " ", x).strip()
        x = re.sub(r"^([-–]?\s*)[A-Z][A-Z0-9 .'-]*:\s+", r"\1", x).strip()
        if x.strip("-– "):
            out.append(x)
    return out
