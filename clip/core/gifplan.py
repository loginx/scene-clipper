from clip.core.rules import GIF_LADDER


def gif_steps(width, fps):
    steps = [(width, fps)] + [(w, f or fps) for w, f in GIF_LADDER if w < width and (f or fps) <= fps]
    return list(dict.fromkeys(steps))


def next_step(steps, i, mb, max_mb):
    sw, sf = steps[i]
    est = lambda s: mb * (s[0] / sw) ** 2 * (s[1] / sf) ** 0.6
    return next((j for j in range(i + 1, len(steps)) if est(steps[j]) <= max_mb * 0.95), len(steps) - 1)
