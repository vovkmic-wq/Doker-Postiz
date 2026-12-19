# E7 byte-QA acceptance on VM113

Date: 2026-11-27 (Europe/Moscow). Agent/runtime version: `0.15.28`.

## Result

The exact immutable image `sha256:1ca44e7f493d724e5d2f2950ad3c2b133bf593cdf6a557ffadf5a21ef60cc1ce` ran `run_isolated()` for two synthetic assets on VM113. The host process ran as `uid=65534,gid=988` through `setpriv --reuid=nobody --regid=988 --clear-groups`; no accounts or ACLs were changed.

| Asset | Bytes | SHA-256 | QA state | Receipt SHA-256 |
| --- | ---: | --- | --- | --- |
| Synthetic PNG | 135 | `38e5e25263968c75fb8432b416a313e39c5f6ee42a5f448668a1564d834bd12b` | `image_bytes_verified` | `c486b31c1c4b7d053ee2961e922da809d24bec1cb19ed105cf30f1ca99e2c6da` |
| Synthetic FFmpeg MP4 | 2859 | `dca8a87b2522fdb16475875843ea8bc8081a131e59a18fbca14ce838c2685720` | `video_bytes_verified` | `9b3ad0f5fd176938510c1d91d501c805c6e521222e29ba971632ca0f46036544` |

Both outputs passed `MediaAsset/v1` validation and remained `review_only`, `publishable=false`, `rights=unknown`, and `qa=pending`. No network access or external action occurred. Source hashes and the exact image/runtime pin are in `docs/reuse-manifest.json`.

The MP4 was generated locally from FFmpeg `testsrc` using the pinned image's `imageio_ffmpeg` 0.6.0. This checks byte decoding/receipt flow only; it does not establish A12 real generation, A13 rights/licensing, editorial suitability, or publication readiness.

## Receipt handoff finding

On Docker 29.9.0, `docker exec` could see `/run/output/qa-receipt.json` while the container's PID 1 was alive, but `docker cp CONTAINER:/run/output/qa-receipt.json ...` returned “Could not find the file” for that tmpfs path. The host now invokes a fixed Python reader in the live container. It opens only that path with `O_NOFOLLOW`, requires a regular file, reads at most 262145 bytes, rejects more than 256 KiB or a non-regular/missing file, then validates the JSON/hash and contract on the host before container cleanup.

## Checks

- Exact 0.15.28 local `test_media_qa_docker.py`: 6 passed.
- Ruff on `media_qa_docker.py` and `test_media_qa_docker.py`: passed.
- VM113 `run_isolated()` for both assets under the nonroot identity above: passed.
