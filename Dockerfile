# Paracosm in a container, for those who want one.
#
# The supported way to run the game on a server is the one command (start.sh), which also
# sets it up. This image is the same engine with nothing set up for you: you bring the
# settings file and the keys. How, in `deploy/README.md` under "In a container".
#
# It has not been built or run where it was written: that machine had no container
# daemon. Its layout and environment were tried outside a container, and it is kept to
# what every image of a Python program does.
#
# The engine needs nothing but Python itself, so nothing is installed here.
FROM python:3.12-slim

RUN useradd --system --user-group --home-dir /opt/paracosm --shell /usr/sbin/nologin paracosm \
    && mkdir -p /data /config \
    && chown paracosm:paracosm /data

WORKDIR /opt/paracosm
COPY engine/config/ engine/config/
COPY engine/prompts/ engine/prompts/
COPY engine/strings/ engine/strings/
COPY engine/widgets/ engine/widgets/
COPY engine/worlds/ engine/worlds/
COPY engine/src/ engine/src/
# The terms and notices are sent to players from here, and the pages are served from here.
COPY docs/legal/ docs/legal/
COPY site/ site/
COPY deploy/container.sh /usr/local/bin/paracosm-container

ENV PYTHONPATH=/opt/paracosm/engine/src \
    PARACOSM_ROOT=/opt/paracosm/engine \
    PARACOSM_CONFIG=/config/paracosm.toml \
    PARACOSM_HOME=/data \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# Stories, the ledger and everything that must be kept. Settings are mounted read-only.
VOLUME ["/data"]
USER paracosm

# The game talks to Telegram by asking, so it needs no port open to the outside.
HEALTHCHECK --interval=60s --timeout=15s --start-period=90s --retries=3 \
    CMD ["python", "-m", "paracosm", "health"]

# As the service does: the game does not start while its own checker fails. Any other
# words are one of the game's own commands (deploy/container.sh).
ENTRYPOINT ["paracosm-container"]
CMD ["run"]
