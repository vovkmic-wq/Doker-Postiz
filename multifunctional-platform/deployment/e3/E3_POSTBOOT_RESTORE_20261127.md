# E3 postboot restore checkpoint

Date: 2026-11-27 (Europe/Moscow)
Runtime: VM113, pinned agent `0.15.28`; synthetic E3 profiles only.

## Scope and outcome

After the second authorized VM113 reboot and successful A20 acceptance, the
original E3 test topology was restored. No production service or VM112 was
changed. The A20 one-shot was disabled and its approval marker removed after
receipt validation. Profile schedules and publication remain paused; no
external publication was attempted.

The first postboot inspection found the four Postiz UI containers running
before their UI-specific PostgreSQL, Redis, Elasticsearch and Temporal
dependencies. The missing dependencies were restored by their original Docker
container IDs from the preboot snapshot, in dependency order. The four existing
Postiz UI containers were then stopped and started by their original IDs after
dependencies were ready. No container, database, network or volume was
recreated.

## Evidence

- A20 boot ID: `23f15de9-f6e1-4e5c-8765-d8e2162d62bf`.
- A20 acceptance receipt SHA-256:
  `b535522ed1503a89b8bdc606e79ac80fdc3cd90bd9ea11c2729175420d8d5b44`.
- Baseline comparison: 29/29 expected-running E3 containers retained their
  original container IDs, image IDs, mounts, restart policies, restart counts
  and running state. Postiz host bindings are loopback-only; three profiles
  have no host port binding.
- E8 native browser readback: 4/4 profiles passed after reload. All four
  remained `paused/manual`; activation was paused; sources, publication targets
  and target bindings were zero. HTTP mutations and unexpected external
  requests were zero. Cookie values were neither read nor logged. Each profile
  revision/configuration hash matched the E8 acceptance manifest.
- Browser receipts are retained in the ignored VM113 evidence directory. The
  news receipt SHA-256 is `a64c5c360ae63fbe2e56b3bfae42c289fe155a1587bbb0c98a9a50d6137be392`.
  The recipes/finance/trend-media receipt file SHA-256 is
  `a3247ab840c58a50a00c10f1c9ecb7d10bdd3d740cfb1376875ed08487bb4b42`.
- A04 isolation check passed: 28 services, 13 internal networks, pinned API/UI
  images, distinct per-profile uploads volumes and no cross-profile mount
  overlap.

## Limits

This is a postboot restoration and isolated browser/isolation checkpoint. It
does not count as a 72-hour soak, prove real collection or translation, or
authorize publication. At the end of the check, VM113 reported approximately
2.73 GB `MemAvailable`; subsequent resource tests require a separate bounded
window and fresh memory check.

## Temporal visibility checkpoint before repair

On VM113 the workflow list returned successfully in news and trend-media. In recipes
and finance the namespace lookup succeeded, but listing workflows exceeded the
four-second deadline. The Temporal visibility index was absent in both Elasticsearch
instances. PostgreSQL in each affected stack retained four executions and two current
executions in `temporal-system`. The corresponding counts in `default` were zero.

All twelve profile databases were dumped again and restored into isolated PostgreSQL
containers before repair. Their data fingerprints matched the dumps. A 271152-byte
archive of the twelve dumps, the restore receipt and four logical visibility inventories
was copied to the Windows host, encrypted with CurrentUser DPAPI and verified after
decryption. Its plaintext SHA-256 is
`7130d38dfb0bd3b40e6aeab5ab57deb16bee3a1d60e75a7f48cf15ed8e9f1116`.
The inventories record the state observed after the two indexes disappeared. Restoring
their missing contents still requires separate evidence.
