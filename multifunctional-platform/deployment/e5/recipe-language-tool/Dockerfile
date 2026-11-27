ARG EDITORIAL_BASE=max-postiz-editorial-e1:0.15.28
FROM ${EDITORIAL_BASE} AS verified
RUN /opt/venv/bin/python -c "import importlib.metadata as m, max_postiz_agent as p; assert p.__version__ == '0.15.28'; assert m.version('max-postiz-agent') == '0.15.28'"
USER root
WORKDIR /verify
COPY verify.py language-tool.manifest.json ./
COPY rootfs ./rootfs
RUN /opt/venv/bin/python verify.py && chmod -R a+rX /verify/rootfs && chmod 0444 language-tool.manifest.json

FROM scratch
COPY --from=verified /verify/rootfs /
COPY --from=verified /verify/language-tool.manifest.json /opt/language-tool.manifest.json
USER 10001:10001
WORKDIR /opt/LanguageTool-6.6
ENV LANG=C.UTF-8 HOME=/tmp
EXPOSE 8010
ENTRYPOINT ["/usr/lib/jvm/java-21-openjdk-amd64/bin/java", "-XX:ActiveProcessorCount=1", "-Xms64m", "-Xmx512m", "-Djava.io.tmpdir=/tmp", "-cp", "languagetool-server.jar", "org.languagetool.server.HTTPServer", "--public", "--port", "8010"]
