ARG EDITORIAL_BASE
FROM ${EDITORIAL_BASE}

# Reuse the mobile gateway image's venv and browser dependencies.
USER root
COPY wheel/ /tmp/editorial-wheel/
RUN cd /tmp/editorial-wheel \
    && sha256sum -c SHA256SUMS \
    && /opt/venv/bin/python -m pip install --no-deps --no-index ./max_postiz_agent-0.15.28-py3-none-any.whl \
    && /opt/venv/bin/python -m pip check \
    && rm -r /tmp/editorial-wheel

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp
USER 10001:10001
ENTRYPOINT ["/opt/venv/bin/editorial-agent"]
CMD ["--help"]
