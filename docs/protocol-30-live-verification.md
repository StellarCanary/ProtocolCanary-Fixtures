# Protocol 30 Testnet RPC evidence

The [November 4 Action run](https://github.com/StellarCanary/ProtocolCanary-Action/actions/runs/41810837579)
reported `protocolVersion = 30` on Testnet, while the pinned Protocol 29
fixture expected 29. The Futurenet Protocol 29 check passed in that run.
The [Bell upgrade guide](https://stellar.org/blog/developers/bell-protocol-30-upgrade-guide)
records the Testnet upgrade date.

This candidate uses `getVersionInfo` to check one Protocol 30 Testnet
version field. Its exact live request, response, UTC timestamp, host,
network identity and verification record must come from the existing
read-only tool, not from a mocked test or a manually invented record.

```bash
python3 tools/evidence/capture_live.py protocol-30 \
  --endpoint soroban-testnet.stellar.org \
  --output-dir protocol-30/evidence/live/testnet \
  --require-matched
python3 tools/validate/validate.py protocol-30 \
  --evidence protocol-30/evidence/live/testnet/records
```

The capture tool calls only approved read-only methods, checks the Testnet
network passphrase, and refuses mismatched results. A captured version
number is evidence only for that endpoint and timestamp. It is not
proof that Protocol 30's XDR and other features work.

## Latest-ledger response shape

`p30-rpc-get-latest-ledger` exercises the read-only `getLatestLedger` method.
Its matched Testnet evidence asserts that the response's `protocolVersion` is
30, `id` is a string, and `sequence` is numeric. It does not pin the ledger ID,
sequence value, close time, or any other changing ledger data. The RPC response
contract exposes `protocolVersion`; the fresh capture records that field as
well. `friendbotUrl` is asserted absent because it belongs to `getNetwork`,
not `getLatestLedger`.

This proves only the selected response shape from the captured Testnet
endpoint and time, not complete Protocol 30 compatibility or ledger semantics.

## Health and fee-stats response shapes

The same run checks two response shapes:

| Fixture | Fields proved |
| --- | --- |
| `p30-rpc-health-shape` | `status` equals `healthy`; `latestLedger`, `oldestLedger`, `ledgerRetentionWindow` are integers |
| `p30-rpc-fee-stats-shape` | `sorobanInclusionFee` and `inclusionFee` are objects; `latestLedger` is an integer |

No ledger number, fee value or timestamp is pinned, nothing inside the fee
distributions is checked, and a matching shape is not Protocol 30
compatibility.

## Paged response shapes

The same run checks one bounded page of two more methods:

| Fixture | Request | Checked |
| --- | --- | --- |
| `p30-rpc-get-ledgers-bounded-page` | `getLedgers`, cursor `4294967294`, limit 2 | `ledgers` is an array, the ledger bounds and close times are integers, `cursor` is the request's cursor |
| `p30-rpc-get-transactions-bounded-page` | `getTransactions`, cursor `9223372032559808512`, limit 2 | `transactions` is an array, the ledger bounds and close times are integers, `cursor` is the request's cursor |

Both cursors are past the chain tip, so the endpoint answers with an empty page
that echoes the cursor. This keeps the request valid: a fixed `startLedger`
would leave Testnet's seven-day retention window and fail the weekly run. The
cost is that the live captures contain no ledger or transaction, so they say
nothing about the fields of those records. Non-empty pages and cursor
follow-ups are tested only against the local mock. `getNetwork` in the same
run supplies the observed protocol, because these responses carry none.

These are response-shape checks, not evidence of Protocol 30 compatibility.
The request bounds are in [Scheduled live verification](live-verification.md#bounds-on-the-paged-methods).

As of 2026-12-19 the engine validates a `get-transactions` request but cannot
execute the fixture
([Protocol-Canary #854](https://github.com/StellarCanary/Protocol-Canary/issues/854)):
an engine run of this pack with RPC checks enabled rejects it as unsupported.
The capture tool does not depend on the engine.

Do not change or rewrite Protocol 29 evidence. The upstream version
matrix includes Protocol 30.

## Soroban simulation fixtures

`protocol-30/soroban/` holds three baseline `simulateTransaction` fixtures. They mirror the
Protocol 28 simulation fixtures, so a Protocol 30 result can be compared with the Protocol 28 one.

| Fixture | Invocation | Asserted |
| --- | --- | --- |
| `p30-soroban-native-asset-name` | `name()` on the native-asset Stellar Asset Contract | the simulation succeeds |
| `p30-soroban-sim-error-unknown-function` | a function that contract does not export | `result.error` contains `Error(Value, InvalidInput)` |
| `p30-soroban-sim-error-missing-contract` | `name()` on a well-formed contract id with no instance | `result.error` contains `Error(Storage, MissingValue)` |

**How the observations were made.** On 2026-12-20 (UTC) a standard-library script built each
unsigned `InvokeHostFunction` envelope and posted it to `simulateTransaction` at
`https://soroban-testnet.stellar.org`, whose `getVersionInfo` reported `protocolVersion` 30. The
envelope fields follow `canary-soroban`'s `build_invoke_transaction_envelope`: ed25519 source
account, fee 100, the fixture's sequence number, no preconditions, no memo, one operation with no
operation source, an empty `auth` vector, `TransactionExt::V0`, `ENVELOPE_TYPE_TX`, no signatures.
Nothing was signed or submitted. A positive control ran first in the same session: `name()` on the
native-asset contract returned `AAAADgAAAAZuYXRpdmUAAA==` (the `ScVal` string `native`) and `decimals()`
returned `AAAAAwAAAAc=` (`u32` 7), the values the Protocol 28 smoke fixture records.

**What this is and is not.** The Protocol-Canary `stellar-canary` binary was not built on the
authoring machine, so these baseline fixtures have not been run through its check; and
`tools/evidence/capture_live.py` captures RPC fixtures only. The baseline fixtures' CF-04 records
are structural and say only that the files pass repository validation.
The Protocol 30 release gate treats them like offline XDR vectors: a structural record is
required and no live-evidence claim is made for them, while the RPC fixtures still need fresh live
evidence. Each fixture is a live-network observation at one endpoint and time, not an offline vector. They
do not verify CAP-specific host behavior, contract execution, resource estimation or any other
network, and only the stable `Error(<type>, <code>)` form is asserted, never the diagnostic wording.
Re-observe them with the same method when a release needs fresh evidence.

### CAP-84 W-address argument observation

`p30-soroban-cap84-muxed-contract-address` adds one `address` argument carrying a valid CAP-84
`W...` StrKey to the native XLM SAC's read-only `balance()` invocation. The fixture uses a
deterministic contract ID derived from SHA-256 of
`protocol-canary-cap84-muxed-contract-argument` and muxed ID `0x0102030405060708`.

Three unsigned `simulateTransaction` requests to `https://soroban-testnet.stellar.org` on
2026-12-23 returned `HostError: Error(Value, UnexpectedType)`. The committed capture records the
request, response, Testnet `getNetwork` identity and `getVersionInfo` protocol 30 observation from
the same run. The matching `live-simulation` record in
`protocol-30/soroban/evidence/records/` binds the capture to the fixture bytes; it is kept outside
the release gate's required structural-record directory. The
fixture therefore asserts the observed rejection, not a guessed successful result: the current SAC
`balance()` implementation rejects this address variant. It does not claim that arbitrary
contracts accept W addresses or establish complete CAP-84 host behavior.

The fixture follows CAP-84 at the pinned revision in its `source_reference`; the W StrKey version
and payload layout are pinned to `rs-stellar-strkey` commit
[`b1c198b2fd9385bce6b496b8ae94098fc5c00216`](https://github.com/stellar/rs-stellar-strkey/commit/b1c198b2fd9385bce6b496b8ae94098fc5c00216).
The Engine's builder support was merged in
[Protocol-Canary PR #1032](https://github.com/StellarCanary/Protocol-Canary/pull/1032). The
Protocol-Canary binary was not available here, so the captured unsigned envelope was assembled
from the documented envelope shape and checked offline by the repository's XDR decoder; it was not
run through the Engine fixture runner. Nothing was signed or submitted.

## Action weekly live workflow

[ProtocolCanary-Action PR #554](https://github.com/StellarCanary/ProtocolCanary-Action/pull/554),
merged on 2026-11-05 at 07:53 UTC, split the Action's weekly live workflow
into two separate network checks with their own fixture pins:

- **Testnet, Protocol 30 RPC identity.** The leg checks out this repository
  at commit `9feb1a85f64cd43201685fe233bf9ef15a38a752` (the merge of this
  repository's PR #489) and runs `protocol-30/`. It asserts only that
  Testnet's `getVersionInfo` reports `protocolVersion = 30`. That commit is
  not a released fixture pack.
- **Futurenet, Protocol 29.** The leg keeps the published Protocol 29 pack,
  `fixtures-p29-v0.1.1` (commit `347ad6846d46b7bdf605a299501354563d79f2d9`),
  because Futurenet reported Protocol 29 when the PR was merged.

The first run after the merge,
[run 41990892418](https://github.com/StellarCanary/ProtocolCanary-Action/actions/runs/41990892418)
(manual dispatch on `main` at the merge commit, 2026-11-05 07:57 UTC),
succeeded: the "Live canary (Protocol 30 testnet)" and "Live canary
(Protocol 29 futurenet)" jobs both passed.

These are two independent RPC checks, one per network. Neither is evidence
of full Protocol 30 compatibility: they do not verify Protocol 30 XDR,
Soroban or transaction behaviour, and they make no claim about Mainnet.
The run does not change the verification records in this repository.
This page records that one run; later scheduled results are in the
[workflow's run history](https://github.com/StellarCanary/ProtocolCanary-Action/actions/workflows/weekly-live.yml).
