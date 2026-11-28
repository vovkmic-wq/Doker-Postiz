FROM max-postiz-linux:0.15.28-e3-28f80a792983

RUN /opt/venv/bin/python -c "import importlib.metadata as m, max_postiz_agent as p; assert p.__version__ == '0.15.28'; assert m.version('max-postiz-agent') == '0.15.28'"

COPY --chown=0:0 pm2.idle.config.cjs /adapter/idle-candidate/pm2.idle.config.cjs
COPY --chown=0:0 start-production.sh /adapter/idle-candidate/start-production.sh
RUN chmod 0555 /adapter/idle-candidate/start-production.sh \
    && chmod 0444 /adapter/idle-candidate/pm2.idle.config.cjs

CMD ["/bin/sh", "/adapter/idle-candidate/start-production.sh"]
