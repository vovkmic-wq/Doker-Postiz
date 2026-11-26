ARG EDITORIAL_BASE=max-postiz-editorial-e1:0.15.28
FROM ${EDITORIAL_BASE}

# Refuse a base whose active interpreter does not import the exact approved package.
RUN /opt/venv/bin/python -c "import importlib.metadata as m, max_postiz_agent as p; assert p.__version__ == '0.15.28'; assert m.version('max-postiz-agent') == '0.15.28'; print(p.__file__)"

WORKDIR /opt/profile-api
COPY registry.py validate_profiles.py profile.schema.json profile_activation.py profiles_api.py profiles_api_entry.py profiles_registry_init.py ./

ENV PYTHONPATH=/opt/profile-api
EXPOSE 18092
ENTRYPOINT ["python", "-m", "profiles_api_entry"]
