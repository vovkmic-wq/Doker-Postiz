ARG EDITORIAL_BASE
FROM ${EDITORIAL_BASE}

USER root
RUN /opt/venv/bin/python -c "import importlib.metadata as m, max_postiz_agent as p; assert p.__version__ == '0.15.28'; assert m.version('max-postiz-agent') == '0.15.28'"

COPY llama-runtime-context/runtime.lock.json /tmp/runtime.lock.json
COPY llama-runtime-context/verify_runtime.py /tmp/verify_runtime.py
COPY llama_entry.py /opt/e2/llama_entry.py
RUN /opt/venv/bin/python /tmp/verify_runtime.py \
      --check-lock --lock /tmp/runtime.lock.json
COPY llama-b12711-bin-ubuntu-x64.tar.gz /tmp/llama-runtime.tar.gz
COPY libgomp1_12.2.0-14+deb12u1_amd64.deb /tmp/libgomp1.deb
RUN /opt/venv/bin/python /tmp/verify_runtime.py \
      --archive /tmp/llama-runtime.tar.gz --lock /tmp/runtime.lock.json \
      --libgomp-deb /tmp/libgomp1.deb \
      --destination /runtime \
    && chmod 0555 /runtime /runtime/llama-server \
    && find /runtime -type f ! -name llama-server -exec chmod 0444 {} + \
    && rm -f /tmp/llama-runtime.tar.gz /tmp/libgomp1.deb /tmp/runtime.lock.json /tmp/verify_runtime.py
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 LD_LIBRARY_PATH=/runtime
USER 10001:10001
ENTRYPOINT ["/opt/venv/bin/python", "/opt/e2/llama_entry.py"]
