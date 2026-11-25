# E3 profile templates

`profile.schema.json` defines the version 1 configuration shape. The five JSON
files under `examples/` are inert templates: they contain no source URLs or
real publication targets, each instance is paused/manual, and generation is
disabled. They are examples for future separate copies, not runnable channel
configurations.

Validate the templates with:

```powershell
py multifunctional-platform/profiles/validate_profiles.py
py -m pytest multifunctional-platform/profiles/test_validate_profiles.py -q
```

The validator rejects active/unpaused templates, external targets, sources,
short/catch-up schedules, invalid timezones, duplicate instance IDs, and
secret-like configuration keys. It does not configure Postiz, create databases,
or enable any sender. Activation policy storage, profile registry API/UI,
cross-instance DB/volume enforcement, and runtime provisioning remain open E3
work.
