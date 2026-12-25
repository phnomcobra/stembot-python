# Changelog

## [3.1.0] - 2026-12-21

### Added
- `max_message_size` field on `NetworkMessagesRequest`, enforced by `filter_network_messages` — drops any polled message whose serialized JSON exceeds the configured byte size, responding with an error `TICKET_RESPONSE` (swapped `src`/`dest`) when the dropped message was a `TICKET_REQUEST`.
- `stembot/nonce.py` — in-memory, thread-safe `check_nonce` cache that rejects replayed AES nonces within a rolling `NONCE_EXPIRATION_SECS` window, sweeping expired entries lazily on each check.
- `control_handler`/`mpi_handler` now validate the `Nonce`/`Tag`/`Key-UUID` headers up front (`400` if missing/malformed) and reject replayed nonces via `check_nonce` (`409`) before processing the request body.
- Unit tests covering `max_message_size` filtering (`test_messaging.py`, `test_network.py`), `stembot/nonce.py`'s accept/reject/expiration/concurrency behavior (`test_nonce.py`), and `KeyManager.delete_expired_keys`'s unknown-key sweep (`test_crypto.py`).

### Changed
- Raised the minimum supported Python version from `3.10` to `3.11`; added a `Python :: 3.13` classifier and dropped the `Python :: 3.10` classifier.
- Bumped `requests` (`2.33.0` → `2.34.2`), `pycryptodome` (`3.21.0` → `4.8.0`), `pydantic` (`2.14.1` → `2.14.4`), `devtools` (`0.12.2` → `0.13.0`), `click` (`^8.3.2` → `^8.5.1`), `fastapi` (`^0.135.3` → `^0.168.3`), `uvicorn` (`^0.44.0` → `^0.58.0`), `filelock` (`^3.0` → `^4.1.0`), and `pylint` (`^3.0` → `^4.2.1`); synced the Docker image's pre-installed pinned versions to match.
- Lowered `Config`'s default `max_weight`, `ticket_timeout_secs`, and `message_timeout_secs` from `600` to `60`.

### Fixed
- `check_ticket` now also surfaces the ticket's `error` field (previously left unset), so polling a ticket's status reflects a rejection (e.g. a `max_message_size` filter drop) without requiring a full `READ_TICKET`.
- `bench`'s `_bench` now polls tickets via the shared `poll_ticket` helper (`CheckTicket` poll → `READ_TICKET` once serviced) instead of a `CheckTicket`-only loop, and counts a ticket as incomplete if it has a ticket-level error, a form-level error, or no `service_time`. Previously only `CheckTicket.error` was checked, which never reflected a failure reported via the serviced form itself (e.g. a destination agent rejecting an `inbound_size` that exceeds its own message-size limit), so the inbound direction silently counted such failures as successful transfers.
- `KeyManager.delete_expired_keys` now sweeps the full key collection and destroys any key of type `UNKNOWN` in addition to ones past `expire_time`, instead of relying solely on an `expire_time`-indexed query. `UNKNOWN` stubs (e.g. left behind when `delete_dist_key` looks up an already-destroyed key id) are never committed, so they have no index entries and were previously invisible to this sweep, left to accumulate indefinitely.
- Removed the duplicate `stderr` logging handler in `init_logger`, which caused every log record to be emitted twice (once via the file handler, once via the bare stderr handler).

## [3.0.1] - 2026-10-24

### Changed
- Added Python 3.14 support — Docker base image bumped to `python:3.14-slim`, `Python :: 3.14` classifier added, and `pydantic` bumped from `2.10.6` to `2.14.1` (pulling in a `pydantic-core` release with prebuilt Python 3.14 wheels) while keeping the existing `>=3.10` floor.
- Hardened `ControlForm`/`NetworkMessage` model discrimination: every control-form subtype's `type` field is now `Literal[...]` pinned to its own enum value (rather than the plain `ControlFormType`/`NetworkMessageType`), and `ControlFormTicket.form`/`NetworkTicket.form` now declare `Field(discriminator='type')`, so pydantic always resolves the wrapped form to the correct subtype instead of relying on left-to-right union matching.

### Fixed
- `Document.__init__` and `dao/utils.py`'s in-memory lock no longer pass deprecated positional arguments to `sqlite3.connect()` / `threading.RLock()`, eliminating `DeprecationWarning`s under Python 3.14.

## [3.0.0] - 2026-10-19

### Changed
- **Breaking: removed the shared encryption secret** — `Config.key`, `AGT_SECRET`, and `agt-configure --secret` are gone. Control forms and network messages are no longer secured by a single shared key.
- Every request now carries a `Key-UUID` header; `AgentClient` resolves a per-peer key via `KeyManager.resolve_key_objuuid()` (preferring `DIST` > `USER` > `AUTO`, longer TTL breaking ties) instead of using one static key for all peers.
- `KeyManager`'s keyring store is now configured once per process at import time rather than on every `KeyManager()` instantiation, removing a hot-path race on the native/file-backed credential store.
- `bench` combines the `OUT`/`IN` rows into a single row per size/concurrency, showing paired `out / in` values for Elapsed, Success, and Bandwidth.

### Added
- `stembot/crypto.py` — `KeyManager` lifecycle for `USER` (passphrase-derived), `AUTO` (random fallback), and `DIST` (peer-exchanged) keys, including expiration, rotation, and deprecation handling.
- `ExchangeKeys` network message and `rotate_and_exchange_keys` scheduled task for automatic key exchange between peers.
- `agt-control set-user-key` — remotely bootstrap a passphrase-derived user key on an agent.
- `agt-control test` — generates and runs a synthetic `unittest` suite that exercises control forms/tickets against one or more agents.
- `--user-key-objuuid`/`--user-key-passphrase`/`--user-key-agtuuid` options on `agt-configure`, and matching `AGT_USER_KEY_OBJUUID`/`AGT_USER_KEY_PASSPHRASE`/`AGT_USER_KEY_AGTUUID` environment variables.
- `scripts/agt-control.sh` — passthrough script to run `agt-control` inside the deployed c1 container; `scripts/stat.sh` now accepts an optional `agtuuid` argument.
- Unit tests covering `stembot/crypto.py`, `stembot/models/crypto.py`, `ExchangeKeys` serialization, and the updated `AgentClient` key-resolution/401 behavior.

### Fixed
- `AgentClient` deletes a rejected distributed key on a `401` response so a fresh key is resolved on the next request, instead of retrying the same doomed request.
- `resolve_agent_key()` now wraps `KeyManager.decrypt_key()`'s `KeyError` as `ValueError`, matching its documented exception contract.

## [2.1.1] - 2026-08-01

### Changed
- Bumped project version from `2.1.0` to `2.1.1`.
- Separated filtering functionality from `pull_network_messages`.
- Added `pull_filtered_network_messages` and `filter_network_messages` to messaging.

## [2.1.0] - 2026-07-25

### Added
- `network_whitelist` and `control_whitelist` fields on `NetworkMessagesRequest` for server-side filtering of polled messages.
- Unit tests for whitelist handling in `pull_network_messages`.

### Changed
- `pull_network_messages` now applies whitelist filtering using filtered lists rather than in-place removal during iteration.

### Fixed
- Conversion of queued ticket-request messages to `NetworkTicket` now validates from model data before generating whitelist rejection responses.
- Serialization/deserialization tests for `NetworkMessagesRequest` now cover the new whitelist fields.

## [2.0.0] - 2026-05-18

### Changed
- **Breaking: binary transport encoding** — HTTP bodies are now raw binary (`Content-Type: application/binary`). `Nonce` and `Tag` headers are hex strings (`.hex()` / `bytes.fromhex()`), replacing the previous base64 encoding.
- **`bench` command rewritten** — Benchmarks now use the `Benchmark` control form with server-side payload generation. Output rows match the Rust implementation format: `Dir`, `Elapsed (s)`, `Total Bytes`, `Success`, `Bytes/Op`, `Bandwidth`. Combined bidirectional pass removed; only directional `OUT` and `IN` passes are reported.
- **CLI modularized** — `agt-control` subcommands (`bench`, `delete`, `discover`, `put`, `run`, `stat`) extracted to individual modules under `stembot/cli/`. `stembot/control.py` is now a thin entry-point shim.

### Added
- `Benchmark` control form (`stembot/models/control.py`) with `outbound_size`, `inbound_size`, and `payload` fields.
- `stembot/cli/utils.py` — shared `format_bytes` and `format_bandwidth` formatting helpers and `KB`/`MB`/`GB` constants.
- `limit` reserved attribute name in `Document.find_objuuids` — `limit=N` kwparam caps result count; passing `limit` as a positional param string or to `create_attribute` raises `ValueError`.
- `limit` field on `NetworkMessagesRequest` for server-side message fetch limiting.
- Serialization/deserialization tests for `Benchmark` in `stembot/models/test_control.py`.
- Reserved-attribute and limit-behavior tests in `stembot/dao/test_collection.py`.

### Fixed
- Binary content-type padding errors in `send_control_form` and `send_network_message` caused by applying base64 decoding to a raw binary body.
- `test_agent.py` updated to use hex headers and raw binary body/response, removing stale `b64decode`/`b64encode` usage.

## [1.0.0]

Initial release.
