"""The source, render and maintenance views of the same ffprobe operation."""
import json

from ..errors import ClipError

SOURCE = ("-show_entries",
          "stream=index,codec_type,codec_name,width,height,sample_aspect_ratio,color_transfer,color_primaries,"
          "color_space,color_range,channels,channel_layout:stream_tags=language,title:stream_disposition=default,forced,comment,"
          "hearing_impaired,attached_pic:stream_side_data=dv_profile,dv_bl_signal_compatibility_id,rotation:format=duration")
RENDER = ("-show_entries", "stream=codec_type,width,height:format=duration,size")
FULL = ("-show_streams", "-show_format")
DURATION = ("-show_entries", "format=duration")


def probe_media(runner, path, view=FULL, **options):
    result = runner.run("ffprobe", "-v", "error", *view, "-of", "json", path, check=False, **options)
    if result.returncode:
        raise ClipError(result.stderr.strip()[-300:])
    return json.loads(result.stdout)
