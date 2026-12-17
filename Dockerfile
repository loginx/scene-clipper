FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS media
# Retain signed indexes for this ffmpeg build even after a security update.
RUN printf '%s\n' \
        'deb [check-valid-until=no] https://snapshot.debian.org/archive/debian/20261216T000000Z/ trixie main' \
        'deb [check-valid-until=no] https://snapshot.debian.org/archive/debian-security/20261216T000000Z/ trixie-security main' \
        > /etc/apt/sources.list \
    && rm /etc/apt/sources.list.d/debian.sources \
    && apt-get update --error-on=any && apt-get install -y --no-install-recommends \
        ffmpeg=7:7.1.6-0+deb13u1 fonts-dejavu-core ca-certificates \
    && ffmpeg -hide_banner -filters | grep -w zscale \
    && ffmpeg -hide_banner -filters | grep -w subtitles \
    && ffmpeg -hide_banner -encoders | grep -w libx264 \
    && rm -rf /var/lib/apt/lists/*
COPY constraints.txt ./
RUN pip install --no-cache-dir -c constraints.txt faster-whisper==1.2.1 yt-dlp==2026.12.12
WORKDIR /app

FROM media AS checked
RUN pip install --no-cache-dir jsonschema==4.25.1
COPY clip/ clip/
COPY profiles/ profiles/
COPY schemas/ schemas/
COPY share-clip.py validate_records.py web.py test_*.py ./
COPY player/ player/
RUN --network=none python -m unittest discover

FROM media
COPY --from=checked /app/clip/ clip/
COPY --from=checked /app/profiles/ profiles/
COPY --from=checked /app/player/ player/
COPY --from=checked /app/share-clip.py /app/web.py ./
ENV HF_HOME=/models PYTHONDONTWRITEBYTECODE=1
USER 1000:1000
ENTRYPOINT ["python", "share-clip.py"]
