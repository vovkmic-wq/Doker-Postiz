ARG EDITORIAL_BASE
FROM ${EDITORIAL_BASE} AS unpack
USER root
WORKDIR /build
RUN /opt/venv/bin/python -c "import importlib.metadata as m, max_postiz_agent as p; assert p.__version__ == '0.15.28'; assert m.version('max-postiz-agent') == '0.15.28'"
COPY cli-linux-x64-baseline-2.0.17.tgz serve_opencode.py ./
RUN echo '1e76b987ad8000589135222611d27860548cc85395cdd5983827d8f43389505e  cli-linux-x64-baseline-2.0.17.tgz' | sha256sum --check - \
 && echo 'af550fcc74983b3e349d8dabc9c7c6ef5517fe2a42a8b04cfe16d7a2899e64d1  serve_opencode.py' | sha256sum --check - \
 && tar -xzOf cli-linux-x64-baseline-2.0.17.tgz package/bin/opencode > opencode \
 && echo '783e0feeaa56dd80899f5402c0de47c4c5d6c0ec587bf6940a7437a06cc1f397  opencode' | sha256sum --check - \
 && chmod 0555 opencode && chmod 0444 serve_opencode.py

FROM ${EDITORIAL_BASE}
COPY --from=unpack /build/opencode /usr/local/bin/opencode
COPY --from=unpack /build/serve_opencode.py /opt/opencode/serve_opencode.py
ENV HOME=/tmp PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
RUN /opt/venv/bin/python -c "from importlib.metadata import version; assert version('max-postiz-agent') == '0.15.28'"
ENTRYPOINT ["/opt/venv/bin/python", "/opt/opencode/serve_opencode.py", "--root", "/runtime", "--binary", "/usr/local/bin/opencode", "--port", "4108"]
