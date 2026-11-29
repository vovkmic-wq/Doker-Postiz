ARG EDITORIAL_BASE=max-postiz-e1-01528:locked
FROM ${EDITORIAL_BASE} AS unpack
ARG EDITORIAL_BASE
USER root
WORKDIR /build
RUN test "$EDITORIAL_BASE" = 'max-postiz-e1-01528:locked' \
 && /opt/venv/bin/python -c "import importlib.metadata as m, max_postiz_agent as p; assert p.__version__ == '0.15.28'; assert m.version('max-postiz-agent') == '0.15.28'"
COPY baseline.tgz ./
RUN echo '32bbd467c52d83f90aa6c20846eecdad2870db408b6e26f0e3cda5a6b307c09b532cb25fa11aababd9f5d9e5782c57bb893b43df91a403fab8a67e3fcc8a56cf  baseline.tgz' | sha512sum --check - \
 && tar -xzOf baseline.tgz package/bin/opencode > opencode \
 && echo '523b1502d1d556998b0904235cef65eb1d8cf8362b4e2faa7ae7a170c9a44cd4  opencode' | sha256sum --check - \
 && chmod 0555 opencode

FROM ${EDITORIAL_BASE}
ARG EDITORIAL_BASE
COPY --from=unpack /build/opencode /usr/local/bin/opencode
COPY serve_opencode.py /opt/opencode/serve_opencode.py
ENV HOME=/tmp PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
RUN test "$EDITORIAL_BASE" = 'max-postiz-e1-01528:locked' \
 && echo 'af550fcc74983b3e349d8dabc9c7c6ef5517fe2a42a8b04cfe16d7a2899e64d1  /opt/opencode/serve_opencode.py' | sha256sum --check - \
 && /opt/venv/bin/python -c "from importlib.metadata import version; assert version('max-postiz-agent') == '0.15.28'" \
 && test "$(/usr/local/bin/opencode --version)" = "2.4.2"
ENTRYPOINT ["/opt/venv/bin/python", "/opt/opencode/serve_opencode.py", "--root", "/runtime", "--binary", "/usr/local/bin/opencode", "--port", "4108"]
