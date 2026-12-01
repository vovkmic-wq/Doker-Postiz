# OpenCode 2.0.17 for the 0.15.28 editorial image

The accepted agent source archive pins the Linux x64 baseline executable in
`package-lock.json`. Fetch the tarball from the lock entry
`node_modules/@opencode/cli-linux-x64-baseline` into ignored local storage.
Build on Linux from the accepted E1 agent image:

```sh
python prepare_context.py --source "$SOURCE_01528_ZIP" --package "$OPENCODE_TARBALL" --output "$NEW_CONTEXT"
docker build --network none --build-arg EDITORIAL_BASE="$E1_IMAGE_ID" -t max-postiz-opencode-e2:2.0.17-agent-0.15.28 "$NEW_CONTEXT"
```

The context builder checks the full source archive SHA-256 and npm SHA-512.
The image build checks the tarball SHA-256, the extracted ELF SHA-256 and the
original 0.15.28 process wrapper. No npm installation scripts run. A writable
private volume at `/runtime/data/opencode-runtime` belongs to UID 10001. The
wrapper writes the process credentials there with mode 0600 and listens on
loopback port 4108. Use the same network namespace and private credential
volume for the client. The readiness probe reads the private credential to
check the authenticated version through `/api/info`. It prints only the two
version numbers and authentication status.

A health response identifies the OpenCode process. Model acceptance additionally
requires generation through that process against the pinned private model
endpoints and a verified editorial result.

## VM113 readiness

On 2026-11-27, VM113 built the image from E1
`sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971`.
The resulting image ID was
`sha256:dcf3154b865cebabada2be65f02307f6b71cc6eec79593cca22d1c338ef78cc1`.
Both the authenticated request and the original agent's `OpenCode.probe()`
returned 2.0.17. The image ran as UID 10001 with a read-only root, no network,
and a 768 MiB memory limit. Provide a writable tmpfs
`/tmp:rw,mode=1777,size=256m` for both the version check and the server.
The health receipt SHA-256 was
`ce1c22598d726fda83e6c94d76cd0f7e485388a4af8237cbcd8249d7dbb485da`.
The service exited successfully after cleanup, with no OOM kill.

For a separate generation check, mount `check_generation.py` in the client
and join the pinned llama container's private network namespace. Use the
0.15.28 example provider configuration with the model URL set to
`http://127.0.0.1:8083/v1`. The script accepts one alias, verifies both local
servers, records the intent once, and checks the answer and the native session
journal. Keep the writable runtime, credentials, and journal in private storage.

The VM113 transport rehearsal used a synthetic streaming provider on private
loopback. One native session issued one streaming chat request and returned
the expected fixture answer in 2.499 s. Independent reading found all seven
journal files. The receipt SHA-256 was
`334b7427eb18bccca66b8474728fa827cb00f979db4104bd645dc31c7c0d30bd`.

For the real CPU model check, generate a new context from the accepted source
archive and the verified OpenCode image ID:

```sh
python prepare_generation.py --source "$SOURCE_01528_ZIP" --opencode-image "$OPENCODE_IMAGE_ID" --output "$NEW_CONTEXT"
```

Copy that context to a private directory on VM113's test data volume. After
checking its file hashes, run each model separately on VM113:

```sh
bash "$NEW_CONTEXT/run_generation.sh" "$NEW_CONTEXT" qwen35-9b
bash "$NEW_CONTEXT/run_generation.sh" "$NEW_CONTEXT" qwen25-coder-7b
```

The model and the editor share one private network namespace. Each run verifies
the local GGUF and image IDs and checks available memory before starting the
model. It creates a model-specific directory exactly once and preserves the
native request journal on any generation failure. Both containers are removed
when their check finishes.

## Isolated VM100 readiness, 2026-12-01

The same offline context builder verified the accepted 0.15.28 source archive
and npm tarball. The build used the VM100 test-only editor image
`sha256:85e08a8c4b728e338e05f94a4bdcb36cac1712ce10f19a1c54b86f9fd5d2b7db`
and preserved its layer prefix. OpenCode image
`sha256:b420bfe49127cee444626a67119f4b36a182da0a1f0882211afc4375539871fe`
reported 2.0.17. The native 0.15.28 client and authenticated API probe passed
in a private namespace without networking. The VM100 receipt SHA-256 is
`ce1c22598d726fda83e6c94d76cd0f7e485388a4af8237cbcd8249d7dbb485da`.
This is readiness evidence for the VM100 test image. Its model generation and
NEWS editorial run remain pending.

## Native VM113 model results, 2026-11-27

The 0.15.28 session client called OpenCode 2.0.17, which streamed each request
to the local CPU llama.cpp b12649 server. VM113 had 8,878,152 KiB available
before starting. The launcher verified each GGUF SHA-256 before load and used
a separate no-network namespace for each model. The client joined that
namespace to access only loopback. Each model received one synthetic question.

| Model alias | Expected and received answer | Session time | Generation receipt SHA-256 |
| --- | --- | ---: | --- |
| `proxmox/qwen35-9b` | green | 27.478 s | `fbc940723d9cb5c4620a31a4b962442d1e913586f877712d6ed81d7764bc423d` |
| `proxmox/qwen25-coder-7b` (Ministral) | yellow | 27.736 s | `46de6d5b25bd27044441288e936d40494b4003583f44695b1819253b1259b499` |

After both containers for each request exited, an independent read on VM113
recomputed all seven native journal hashes per session and verified the alias,
prompt hash, HTTP 200 response, decoded text and text hash. All four containers
reported `OOMKilled=false`. The controller exited with status 0.

These timings measure one short response per model. The four-profile soak
still requires measured latency and correct articles for the full editorial
prompts under concurrent collection.
