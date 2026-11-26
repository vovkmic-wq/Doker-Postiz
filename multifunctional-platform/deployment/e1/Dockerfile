ARG EDITORIAL_BASE
FROM ${EDITORIAL_BASE}

# Reuse the mobile gateway image's venv and browser dependencies.
USER root
COPY wheel/ /tmp/editorial-wheel/
RUN cd /tmp/editorial-wheel \
    && printf '%s  %s\n' '95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446' 'max_postiz_agent-0.15.28-py3-none-any.whl' | sha256sum --check - \
    && /opt/venv/bin/python -m pip install --no-deps --no-index ./max_postiz_agent-0.15.28-py3-none-any.whl \
    && /opt/venv/bin/python -m pip check \
    && /opt/venv/bin/python -c "import importlib.metadata as m, max_postiz_agent as p; assert p.__version__ == '0.15.28'; assert m.version('max-postiz-agent') == '0.15.28'" \
    && rm -r /tmp/editorial-wheel

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp
USER 10001:10001
ENTRYPOINT ["/opt/venv/bin/editorial-agent"]
CMD ["--help"]
