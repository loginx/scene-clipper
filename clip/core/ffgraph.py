from clip.core.layout import sub_style
from clip.core.rules import SUB_STYLE


def picture(v, w, h, hdr):
    """Scale to w x h and convert to SDR BT.709 yuv420p (tone-mapping HDR: zscale to linear light, hable, back)."""
    if hdr:
        tin = "smpte2084" if hdr == "pq" else "arib-std-b67"
        return (f"zscale=w={w}:h={h}:filter=spline36:tin={tin}:min={v.get('color_space') or 'bt2020nc'}:"
                f"pin={v.get('color_primaries') or 'bt2020'}:rin={v.get('color_range') or 'tv'},"
                "zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,"
                "zscale=t=bt709:m=bt709:r=tv,format=yuv420p,setsar=1")
    return f"scale={w}:{h}:flags=lanczos:out_color_matrix=bt709:out_range=tv,format=yuv420p,setsar=1"


def subtitles_filter(srt, w, h, style=None):
    return f"subtitles={srt}:fontsdir=/fonts:force_style='{style or sub_style(w, h)}'"


def video_graph(v, vi, w, h, hdr, subs, pre="", post="", style=SUB_STYLE):
    """Filtergraph -> [vo]: optional prefix (fps), picture, optional filter after it (denoise), then burned subtitles
    (sliced .srt or overlaid image), so the captions are drawn on the finished picture. style: SUB_STYLE for the GIF
    (unchanged since 2026-11-25), sub_style(w, h) for an MP4."""
    chain = f"[0:{vi}]{pre}{picture(v, w, h, hdr)}{',' + post if post else ''}"
    if subs and subs[0] == "srt":
        return f"{chain},{subtitles_filter(subs[1], w, h, style)}[vo]"
    if subs and subs[0] == "image":
        return f"{chain}[v];[0:{subs[1]}]scale={w}:-1[s];[v][s]overlay=(W-w)/2:H-h[vo]"
    return f"{chain}[vo]"
