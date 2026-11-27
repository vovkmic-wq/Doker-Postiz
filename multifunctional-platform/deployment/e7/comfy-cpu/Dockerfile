ARG EDITORIAL_BASE=max-postiz-editorial-e1:0.15.28
FROM ${EDITORIAL_BASE}
RUN /opt/venv/bin/python -c "import importlib.metadata as m, max_postiz_agent as p; assert p.__version__ == '0.15.28'; assert m.version('max-postiz-agent') == '0.15.28'"
USER root
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 HOME=/tmp/comfy
WORKDIR /opt/comfy
# The provider has its own Python environment; the original agent remains intact.
RUN /opt/venv/bin/python -c "import sys; assert sys.version_info[:2] == (3, 12)" \
    && /opt/venv/bin/python -m venv --without-pip /opt/comfy-venv
COPY requirements.lock runtime.lock.json /opt/comfy-lock/
RUN --mount=type=bind,source=wheelhouse,target=/wheelhouse,readonly \
    /opt/venv/bin/python -m pip --python /opt/comfy-venv install --no-cache-dir --no-index --no-deps --require-hashes --find-links /wheelhouse -r /opt/comfy-lock/requirements.lock \
    && /opt/venv/bin/python -m pip --python /opt/comfy-venv check
RUN --mount=type=bind,source=comfyui.tar.gz,target=/tmp/comfyui.tar.gz,readonly \
    echo 'adc831a3215d6181a8b3f6e801222a710f3baa8056101b9afdca1a05ed4973a3  /tmp/comfyui.tar.gz' | sha256sum -c - \
    && tar --extract --gzip --strip-components=1 --file=/tmp/comfyui.tar.gz --no-same-owner --no-same-permissions \
    && /opt/comfy-venv/bin/python -c "import torch,torchvision;assert torch.__version__=='2.10.0+cpu' and torch.version.cuda is None and torchvision.__version__=='0.25.0+cpu'"
RUN install -d -o 10001 -g 10001 /outputs
ENV USER=comfy LOGNAME=comfy
USER 10001:10001
EXPOSE 8188
ENTRYPOINT ["/bin/sh","-ec","mkdir -p /tmp/comfy/user /tmp/comfy/input /tmp/comfy/tmp && exec /opt/comfy-venv/bin/python /opt/comfy/main.py --cpu --offline --disable-all-custom-nodes --disable-auto-launch --disable-metadata --listen 0.0.0.0 --port 8188 --user-directory /tmp/comfy/user --input-directory /tmp/comfy/input --temp-directory /tmp/comfy/tmp --output-directory /outputs --database-url sqlite:////tmp/comfy/user/comfy.db"]
