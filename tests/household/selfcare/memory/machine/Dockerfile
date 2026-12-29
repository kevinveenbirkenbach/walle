FROM debian:13.8-slim@sha256:faa19aad47c2bab02ff384beff2e98af8a452d6a089015a639b502e123d48979
RUN rm -rf /var/lib/apt/lists/* && apt-get -o Acquire::Retries=3 update && apt-get -o Acquire::Retries=3 install --yes --no-install-recommends 'python3=3.13.*' 'systemd=257.*' && rm -rf /var/lib/apt/lists/*
COPY _eat.py _limits.py /
CMD ["/usr/lib/systemd/systemd", "systemd.unit=basic.target"]
