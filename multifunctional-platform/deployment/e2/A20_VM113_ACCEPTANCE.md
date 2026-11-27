# A20 VM113 boot acceptance

This records the isolated post-boot run of the 0.15.28 E1 synthetic acceptance
fixture. VM112 and production servers were not changed. No MAX or Telegram
delivery was attempted.

## Storage and startup recovery

The first authorized VM113 reboot exposed that the dedicated editorial disk was
not in `/etc/fstab`. Its ext4 UUID was
`53669360-37ee-4259-a109-287c190cb355` (label `maxpostiz-e1`). The A20 systemd
condition correctly skipped execution because the mount and marker were
unavailable. No A20 receipt or containers were created on that boot. The
pre-existing lower mountpoint contained 32 directory entries, zero files and
zero symlinks; a mode-0600 tar archive and copy of the prior `fstab` were
retained on VM113.

The UUID is now persistently mounted at `/srv/max-postiz-e1`. Both Docker and
the A20 unit require `/srv/editorial-containers` and `/srv/max-postiz-e1` before
starting, so bind mounts cannot fall through to directories on the root disk.
`systemd-analyze verify` passed. `findmnt --verify --verbose` found no errors
and reported only the pre-existing `/swapfile` type warning. The read-only A20
preflight passed before the second reboot with 11,327,972 KiB available RAM.

## Successful automatic run

The second boot ID was
`23f15de9-f6e1-4e5c-8765-d8e2162d62bf`. The editorial and Docker volumes were
mounted by UUID before Docker and A20 started. The unit ran automatically and
finished successfully. Receipt:

- Guest path: `/srv/max-postiz-e1/a20-prep-20261127/receipts/23f15de9f6e14e5c8765d8e2162d62bf.json`
- Receipt SHA-256: `b535522ed1503a89b8bdc606e79ac80fdc3cd90bd9ea11c2729175420d8d5b44`
- Receipt mode: `0600`; schema validation passed against the exact boot ID.
- Agent image: `sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971` (0.15.28)
- Postiz image: `sha256:b6d97b1ab260cc218fd02887f81ce2bcee5f7bb5575f8fea3adb3c70b45c9bd9`
- Continuous PostgreSQL-backed fixture tests: 3 passed.
- Native Postiz HTTP/editorial worker fixture: passed.
- Synthetic dispatches: 1; repeats: 0; external publications: 0.
- Internal-only Docker network: `198.18.25.0/27`; worker result SHA-256:
  `53de1647d6e55bad9d787528eb373e4758c2ea53d50828ed6e959ba97fd09b01`.
- A20 containers/networks remaining after cleanup: 0; OOM events: 0.

The legacy host worker 0.14.5 and restart watcher remain disabled and inactive.
After receipt validation, the one-shot A20 unit was disabled and its mode-0600
approval marker removed, preventing synthetic work on later ordinary boots.
The persistent fstab entry and mount dependencies remain in place. Fstab,
unit, script and private preboot/underlay copies are retained in the guest's
ignored A20 evidence directory; this document contains hashes and no secrets.

This acceptance verifies startup, collection/check/dispatch behavior with
synthetic fixtures. It does not claim real source collection, translation
quality, channel delivery, or a live external publication.
