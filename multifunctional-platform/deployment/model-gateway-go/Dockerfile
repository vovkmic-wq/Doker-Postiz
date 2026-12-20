FROM scratch
ENV NEWS_MINISTRAL=reserve
COPY --chmod=0555 model-gateway /model-gateway
USER 10001:10001
ENV NEWS_AGENT_VERSION=0.15.28
ENTRYPOINT ["/model-gateway"]
HEALTHCHECK --interval=30s --timeout=10s --retries=3 CMD ["/model-gateway","healthcheck"]
