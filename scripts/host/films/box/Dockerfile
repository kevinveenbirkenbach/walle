FROM debian:13.8-slim@sha256:faa19aad47c2bab02ff384beff2e98af8a452d6a089015a639b502e123d48979
RUN rm -rf /var/lib/apt/lists/* && apt-get -o Acquire::Retries=3 update && apt-get -o Acquire::Retries=3 install --yes --no-install-recommends chromium ffmpeg fonts-dejavu-core fonts-noto-core fonts-noto-color-emoji libegl1 libgl1 libgles2 libvulkan1 python3 && rm -rf /var/lib/apt/lists/*  # nocheck: coding.dockerfile -- the browser has to be the newest repaired one, so no version is pinned
ENV NVIDIA_DRIVER_CAPABILITIES=graphics,utility HOME=/tmp XDG_CONFIG_HOME=/tmp XDG_CACHE_HOME=/tmp
COPY browser.py film.py /app/
USER 65534:65534
ENTRYPOINT ["timeout", "--kill-after=10", "1800", "python3", "-I", "/app/film.py"]
