ARG EDITORIAL_BASE=max-postiz-editorial-e1:0.15.28
FROM ${EDITORIAL_BASE}

WORKDIR /opt/profile-api
COPY registry.py validate_profiles.py profile.schema.json profiles_api.py profiles_api_entry.py profiles_registry_init.py ./

ENV PYTHONPATH=/opt/profile-api
EXPOSE 8089
ENTRYPOINT ["python", "-m", "profiles_api_entry"]
