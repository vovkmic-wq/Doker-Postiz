# A20: autonomous synthetic acceptance after VM boot

This is a one-shot **acceptance fixture**, not a publishing service. It reuses
the E1 Compose entrypoints on VM113 and the pinned `0.15.28` application image.
Every container is attached to a temporary Docker network declared `internal`;
the stack has no published ports, no real integrations and no platform
credentials. The native MAX browser path is fulfilled by the local HTML fixture.
The receipt requires exactly one synthetic dispatch, zero replays and zero
external publications.

The run executes the existing PostgreSQL-backed autonomous-lifespan tests for
source/preparation and checks, then the existing E1 native Postiz worker path.
The test quality/source adapters are fixtures; this proves the unattended
container lifecycle and synthetic publication path, not live collection,
translation quality or delivery.

## Guest preflight and installation

Run these steps only on the isolated VM113 fixture. The host-side
`max-postiz-editorial.service` (0.14.5) and its restart path must remain disabled
and inactive. The legacy package files are retained. Do not use that service as
an A20 entrypoint.

Copy the script to `/usr/local/sbin/a20-synthetic-acceptance.sh` with mode 0755,
and install this unit as
`/etc/systemd/system/a20-synthetic-acceptance.service` with mode 0644. Confirm
the Docker root and editorial data directory each resolve to their expected
separate mounted volumes (`/srv/editorial-containers` and
`/srv/max-postiz-e1`). The script fails closed unless at least 6 GiB is
available to the guest, 4 GiB on `/`, and 8 GiB on each mounted data volume; it
also verifies all pinned image IDs before creating containers.

Run `a20-synthetic-acceptance.sh preflight` to check mount, disk, memory, images,
legacy unit state and the temporary network subnet. It does not start containers.
The `/27` subnet `198.18.25.0/27` must be unused in both routes and Docker
networks; change it only after an explicit overlap check. The Compose overlay
also caps service memory and CPU. All image pulls/builds are disabled.

Do not create `ENABLE_AFTER_ROOT_APPROVAL`, enable the unit, or reboot until the
separate Wan inference/weight-transfer window is complete and root has approved
the reboot window. When authorized, create the marker mode 0600, run
`systemctl daemon-reload`, enable the unit, and reboot VM113. This unit is
deliberately guarded by that marker so an ordinary restart cannot launch the
acceptance stack prematurely.

## Evidence after the coordinated reboot

The unit runs once per boot and does not restart after failure. It writes a
mode-0600 JSON receipt beneath
`/srv/max-postiz-e1/a20-prep-20261127/receipts/`, then removes its temporary
Compose containers and internal network. It does not delete volumes. The
receipt contains pinned image IDs, fixture counts, network scope and a hash of
the redacted worker result; it contains no password, cookie, owner ID or raw
Postiz response.

Acceptance requires a new boot ID, a passed receipt, one synthetic dispatch,
zero repeats, zero external publications, the exact `0.15.28` image IDs and no
listener from the disabled legacy host service. E3 UI containers with
`restart=no` are expected to remain stopped after reboot; profile APIs and
their own stores are independent of this temporary E1 project.

The present preboot evidence (one E1 embedded smoke and three continuous-fixture
tests passed) does not prove the native Postiz full-stack run or a VM reboot.

On 2026-11-27 the guarded unit and script were installed on VM113, but the unit
was left disabled/inactive and the approval marker was absent. The guest
preflight passed with the pinned images and separate data/Docker volumes. The
script's synthetic owner/organization JSON parsing was tested after correcting
the Bash capture expression. This still does not count as the full A20 run.

After a coordinated reboot, E3 profile APIs and PostgreSQL are expected to
autostart (`unless-stopped`), while UI Postiz and its Redis/Temporal/Elasticsearch
dependencies use `restart=no` and remain stopped. Verify these states first.
Then restore the four UI projects using the existing isolated Compose files,
without enabling any schedule. Before accepting the restored UI, use the
read-only paused-browser probe to require unchanged revision, paused/manual
state, empty sources, targets and bindings, paused activation and matching
visible configuration. Run the existing A04 stack-isolation checker with the
pinned API/UI image IDs to verify private networks, database and uploads mounts,
read-only secret mounts and cross-profile mount separation. Do not use the
browser creation probe; it creates a new profile.
