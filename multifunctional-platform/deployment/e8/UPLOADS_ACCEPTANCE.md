# E3 Postiz uploads: HTTP and isolated recovery checkpoint

**Date:** 27 November 2026, Europe/Moscow
**Application:** exact `0.15.28` profile API image
**Checkpoint:** VM113 `/srv/max-postiz-e1/e8-e3-upload-volume-checkpoint-4e8c2028/`

This is an independent E3 uploads checkpoint. It does not modify the separate
E8 database/editorial fixture bundle or its restore checkpoint. All test volumes
are synthetic; no source polling, scheduling, publication, or external send ran.

## One native Postiz HTTP upload

Using the local `.invalid` E3 news editor account, the pinned Postiz 2.25.1 UI
login was followed by exactly one `POST /media/upload-server`. The probe did not
read or log cookie values. It then read the media record and fetched the local
`/uploads/` asset. HTTP results were upload `201`, media readback `200`, and
asset readback `200`.

| Check | Result |
| --- | --- |
| Instance/profile | `e3-news` / `news` |
| Synthetic asset | `2026/11/27/f4a8e95d80e7fa59df654b69137e422c.png` |
| Size / mode | 76 bytes / `0644` |
| SHA-256 | `30a8c8869db1eb29f3ca57286b5891353bf793598d0e1419e88cb67b3827aff6` |
| Upload count | 1 |
| Dispatch or publication | none |

The exact image was `sha256:0cda862f6394659a78564b50cf5688c0e2c6c9bc16bb11ebb434d04797510dd0`.
The private VM receipt is `/srv/max-postiz-e1/e8-postiz-upload-20261127/runner/upload.receipt.json`;
the source volume file independently matched the HTTP readback SHA and size.

## Backup and restore of all four volumes

The single run used the same exact `0.15.28` Python image with `--network none`
and a bounded 128 MiB / 0.25 CPU helper. For each source volume it created a
mode-`0600` TAR, restored into a new empty named volume, and compared the full
path/type/size/mode/uid/gid/SHA-256 inventory. The checkpoint directory and
receipt are mode `0700` and `0600`. Volumes in this historical checkpoint were labelled with their
profile, source volume, and `org.maxpostiz.e8.restore-state=verified`.

| Profile | Restore volume | TAR SHA-256 | TAR bytes | Files |
| --- | --- | --- | ---: | ---: |
| news | `e8-uploadrestore-news-4e8c2028` | `1d04a86f789bbf596c5d4177f7462c4bd7af9583377286396b576134b0a71209` | 20480 | 2 |
| recipes | `e8-uploadrestore-recipes-4e8c2028` | `5b503465eb5b1e942ac8d326ab262e070b49a1fcb4d0bb0e3b1414a36a342ee3` | 10240 | 1 |
| finance | `e8-uploadrestore-finance-4e8c2028` | `c39b399ff3a9954f05e9ff59873a957abccdbede1777213265a018451e0396f1` | 10240 | 1 |
| trend-media | `e8-uploadrestore-trend-media-4e8c2028` | `0a7d827cf440fe9c5cad0b4c22dc0ea7351cfd924d61a847432ed89809bce46c` | 10240 | 1 |

The news inventory contains its profile marker and the HTTP-uploaded PNG. The
other three inventories contain only their own marker; the news PNG path is
absent from all of them. `check_stack_isolation.py` passed after restore for 28
services and 13 internal networks; none of the four restore volumes is attached
to a running profile. Original uploads volumes and running UI containers remain
unchanged.

After restoring the volumes, a separate read-only Postiz/BFF/API readback was
run for each profile. All four returned `safe_to_start_postiz`, with
`state=paused`, `approval=manual`, activation `paused`, and zero sources,
publication targets, or target bindings. HTTP mutations were zero. The config
SHA-256 values matched the E3 registry snapshots:

| Instance | Revision SHA-256 | Config SHA-256 |
| --- | --- | --- |
| `e3-news` | `ee21a0167f7682c6aeefbef285fa65b83e4767a1ea605bcc78ad80741f7f1a0c` | `7763819f27c0b7add26ddb9f88430140672ec8102c362adfb0d1b419958de5ec` |
| `e3-recipes` | `85eb2883bf8f0265f644b0c3b01e6ab494d45809072eee1cff17a8078173afab` | `2fde953ac25058df9948e1bcdaaf0a95ef24f9aa694c719c179815a60f83cd2e` |
| `e3-finance` | `ee3fcac2ceb7cbc281ed653898d8f88d24d92156cbbe5b7b2d84844a3d32b750` | `1f4181298f15117b5f161757b993b5d6d9f58dedcedfe83bea983f745a38c472` |
| `e3-trend-media` | `68a670c283a1b83cb5b3ff160681a42279dfb7208b03e315da4de0f85c4ac04d` | `3d0fc00a3704b4ed704967bf96d05170b4c0021c748f1deb1f34011ddea4c3b7` |

The readback used the synthetic `.invalid` editor login and never read or logged
cookie values. A direct `docker inspect` also confirmed `restart=no` for all
four currently running Postiz containers. The new recovery volumes remain
unattached; the readback is a gate for a future one-profile-at-a-time restore,
not an instruction to attach them now.

## Paused startup after restore

The E3 uploads overlay now sets `restart: "no"`: the Postiz UI stays stopped
after a host restart until an operator performs the read-only paused-state gate.
Use `compose.paused-restore.yaml` only for one profile at a time. Before starting
Postiz, read the profile through its running scoped API and confirm `state=paused`,
`approval=manual`, activation `paused`, and empty `sources`, `targets`, and
target bindings. Also verify the chosen external volume labels match that exact
profile and the checkpoint receipt. Do not start a worker or dispatch process.

Run `postiz_paused_readback.py` in the profile's isolated Postiz network namespace
with that profile's private `.invalid` login file mounted read-only. Proceed only
when it returns `state=safe_to_start_postiz`; any other result blocks startup.
For example, for the E3 news fixture on VM113:

```sh
docker run --rm --network container:e3ui-news-postiz-1 \
  --memory=128m --cpus=0.25 --read-only --cap-drop ALL \
  --security-opt no-new-privileges --user 10001:10001 \
  -e E8_TEST_LOGIN_FILE=/run/login.json -e E8_INSTANCE_ID=e3-news \
  --mount type=bind,src=/srv/max-postiz-e1/e3-ui-20261127/postiz-paused-readback.py,dst=/run/probe.py,readonly \
  --mount type=bind,src=/srv/max-postiz-e1/e3-ui-20261127/uistacks/news/e3-browser-login.json,dst=/run/login.json,readonly \
  --entrypoint /opt/venv/bin/python \
  max-postiz-profile-api-e3:0.15.28-registry-aed999b7 /run/probe.py
```

Before mounting a restored volume, supply the private checkpoint directory and the
receipt SHA-256 retained off-host when the checkpoint completed. New volumes are
labelled as candidates at creation. Verification compares their current contents,
owner and reservation to the completed receipt. An interrupted run can leave an
unverified candidate behind. Earlier completed receipts are also supported.

On 27 November, a second VM113 checkpoint created and verified four fresh volumes
with suffix `75db7f8d`. The receipt SHA-256 retained outside the VM was
`4e41f85e3e76bbbd677601b0e42774a33c74a61eabe3bea8a25e7275b9c8662d`.
Each profile passed the selector against its restored volume. All four running
or stopped Postiz containers kept their original uploads mounts.

Example for the news fixture, after the paused-state readback:

```sh
set -e
E8_RESTORE_VOLUME=$(python3 e3_upload_volume_checkpoint.py "$checkpoint_directory"   --verify-for news --receipt-sha256 "$independently_saved_receipt_sha256")
export E8_RESTORE_VOLUME
docker compose -p e3ui-news -f compose.json \
  -f multifunctional-platform/deployment/e8/compose.paused-restore.yaml config --quiet
docker compose -p e3ui-news -f compose.json \
  -f multifunctional-platform/deployment/e8/compose.paused-restore.yaml \
  up -d --no-deps postiz
```

Then rerun the read-only A04 stack checker and verify the expected `/uploads`
volume mount and profile labels. The rehearsal prepared recovery volumes but
did not attach them to the live E3 containers. It does not establish recovery
of external publishing credentials, nor does it change E1 storage.

With Postiz stopped and the profile API running, copy the two baseline hashes
from the table above for the matching profile and run the following command
from this E8 directory on the test guest:

```sh
docker exec -i "e3-$profile-profile-api-1" /opt/venv/bin/python -   --before-start "$expected_revision_sha256" "$expected_config_sha256" < postiz_paused_readback.py
```

This mode reads three owner-scoped endpoints on loopback and compares the
activation revision, profile revision hash and configuration hash. All four
profiles passed while their Postiz containers were stopped during E2. Perform
the browser check again after startup to cover the user's Postiz path.

## Native browser readback after UI recovery

After E2 completed, each original E3 Postiz container was restored with its
saved container ID. The pinned 0.15.28 Python image
`sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971`
ran the new read-only browser probe
[`postiz_paused_browser_readback.py`](postiz_paused_browser_readback.py) with
`/usr/bin/google-chrome`, the profile's `.invalid` login file mounted read-only,
and `--network container:<exact Postiz UI container>`. The browser route guard
allowed only GET/HEAD/OPTIONS to `http://127.0.0.1:14007`; external requests
were aborted before network access. The login POST was fixed to that loopback
origin with redirects disabled. Cookie values were not read, stored, or logged.

Each profile loaded `/profiles`, read its scoped profile, activation, and
bindings through the browser session, compared the visible JSON editor to the
API configuration, reloaded the page, and repeated the readback. All four
passed with the exact hashes in the table above, `paused/manual`, paused
activation, empty sources/targets/bindings, zero HTTP mutations, and zero
unexpected external requests. The private JSONL receipt is on VM113 at
`/srv/max-postiz-e1/e8-ui-browser-20261127-c/probe-output.jsonl`, SHA-256
`94ec63b2f4dc28d1f1cfd37c84cd4869b3df84e62bb770ab82c2562314bb2788`.

The probe source SHA-256 is
`af75e375c4eb8b450cc9e7e528a00f8b00cd08766451e12be15359efcedec73d`.
Exact package 0.15.28 local tests: 12 passed. The browser result establishes
the paused management UI and profile readback for the four synthetic E3 stacks;
it does not establish a live publishing transport or change the acceptance of
other E3 workflows.

## VM113 — восстановленный NEWS UI, 7 декабря 2026

Штатный селектор подтвердил том `e8-uploadrestore-news-75db7f8d` по
независимо сохранённому SHA квитанции. API перед запуском вернул
`safe_to_start_postiz` с точными хешами NEWS из таблицы выше. Обе сети
контейнера подтверждены как внутренние. В 22:40 МСК запущен образ
`sha256:b6d97b1ab260cc218fd02887f81ce2bcee5f7bb5575f8fea3adb3c70b45c9bd9`
с восстановленным томом на `/uploads` и `restart: no`.

Закреплённый браузерный сценарий из сети контейнера вернул `passed`.
После загрузки и одного reload совпали конфигурация и ревизия. Профиль и
активация остались на паузе, согласование ручное, источников, адресатов и
привязок нет. Изменений профиля и неожиданных внешних запросов не было;
четыре известных фоновых запроса заблокированы до сети. Проверка относится
к NEWS. Recipes, Finance и Trend Media с восстановленными томами ещё открыты.
