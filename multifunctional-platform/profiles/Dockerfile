ARG EDITORIAL_BASE=max-postiz-editorial-e1:0.15.28
FROM ${EDITORIAL_BASE}

# Refuse a base whose active interpreter does not import the exact approved package.
RUN /opt/venv/bin/python -c "import importlib.metadata as m, max_postiz_agent as p; assert p.__version__ == '0.15.28'; assert m.version('max-postiz-agent') == '0.15.28'; print(p.__file__)"

WORKDIR /opt/profile-api/profiles
COPY multifunctional-platform/profiles/registry.py multifunctional-platform/profiles/validate_profiles.py multifunctional-platform/profiles/profile.schema.json multifunctional-platform/profiles/profile_activation.py multifunctional-platform/profiles/profiles_api.py multifunctional-platform/profiles/profiles_api_entry.py multifunctional-platform/profiles/profiles_registry_init.py ./
COPY multifunctional-platform/profiles/recipe_schedule_reader.py multifunctional-platform/profiles/recipe_editorial_plan.py multifunctional-platform/profiles/recipe_task_contract.py multifunctional-platform/profiles/recept_http.py ./
COPY multifunctional-platform/contracts/recipes-v1/specs/integration/schemas.json multifunctional-platform/contracts/recipes-v1/specs/integration/openapi.json multifunctional-platform/contracts/recipes-v1/specs/integration/ROLE_HANDOFFS.json /opt/profile-api/contracts/recipes-v1/specs/integration/

ENV PYTHONPATH=/opt/profile-api/profiles
EXPOSE 18092
ENTRYPOINT ["python", "-m", "profiles_api_entry"]
