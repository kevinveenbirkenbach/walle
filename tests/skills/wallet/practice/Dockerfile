FROM debian:13.8-slim@sha256:faa19aad47c2bab02ff384beff2e98af8a452d6a089015a639b502e123d48979
RUN rm -rf /var/lib/apt/lists/* && apt-get -o Acquire::Retries=3 update -q && apt-get -o Acquire::Retries=3 install -y -q --no-install-recommends ca-certificates keepassxc-minimal procps python3 zbar-tools && rm -rf /var/lib/apt/lists/*  # nocheck: coding.dockerfile -- Debian removes old versions, so a pinned one could not be built again
COPY scripts/household/wallet/box/programs.sh scripts/household/wallet/box/backports.sources /programs/
COPY scripts/household/wallet/box/hsd /programs/hsd
RUN bash /programs/programs.sh
COPY scripts/household/wallet /source
COPY tests/skills/wallet/practice/box /practice
COPY tests/skills/wallet/practice/box/_credential_store.py /practice/credential_store.py
COPY inner/skills/walle-account-manage/walle-wallet-use/scripts/vault_door.py /practice/vault_door.py
RUN install -m 0755 /practice/systemctl.sh /usr/local/bin/systemctl \
  && mkdir -p /srv/walle-shared \
  && bash /source/box/install.sh </practice/settings.json \
  && bash /source/box/install.sh </practice/settings.json
CMD ["sleep", "infinity"]
