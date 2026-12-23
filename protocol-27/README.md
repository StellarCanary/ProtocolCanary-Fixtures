# Protocol 27

Protocol 27 ("Zipper") is implemented by Stellar Core 27.x, Stellar RPC
27.x, Soroban host 27.x, and the corresponding `stellar-xdr` and
`soroban-sdk` releases. Its Protocol-version-specific changes are two
Soroban authorization CAPs:

- [CAP-0071-01](https://github.com/stellar/stellar-protocol/blob/master/core/cap-0071-01.md)
  — Authentication delegation for custom (smart-contract) accounts, including
  the `SOROBAN_CREDENTIALS_ADDRESS_WITH_DELEGATES` credential type and the
  `ENVELOPE_TYPE_SOROBAN_AUTHORIZATION_WITH_ADDRESS` signature envelope.
- [CAP-0071-02](https://github.com/stellar/stellar-protocol/blob/master/core/cap-0071-02.md)
  — `SOROBAN_CREDENTIALS_ADDRESS_V2`, an address-bound credential type that
  uses the same new envelope payload to close a narrow cross-account replay
  window.

Both are described in the
[Stellar Zipper, Protocol 27 Upgrade Guide](https://stellar.org/blog/foundation-news/stellar-zipper-protocol-27-upgrade-guide).

## What this pack contains

Five XDR fixtures for the two new `SorobanCredentials` arms, each carried in a
Soroban `TransactionEnvelope`:

| Fixture | Surface | CAP | What it proves |
|---|---|---|---|
| [`xdr/transaction-envelope/p27-xdr-transaction-envelope-soroban-auth-address-v2.toml`](xdr/transaction-envelope/p27-xdr-transaction-envelope-soroban-auth-address-v2.toml) | xdr | — | A Soroban `TransactionEnvelope` with `SOROBAN_CREDENTIALS_ADDRESS_V2` credentials round-trips byte-for-byte. |
| [`xdr/transaction-envelope/p27-xdr-transaction-envelope-soroban-auth-with-delegates-nested.toml`](xdr/transaction-envelope/p27-xdr-transaction-envelope-soroban-auth-with-delegates-nested.toml) | xdr | — | A Soroban `TransactionEnvelope` with `SOROBAN_CREDENTIALS_ADDRESS_WITH_DELEGATES` credentials and a nested delegate round-trips byte-for-byte. |
| [`xdr/transaction-envelope/p27-xdr-transaction-envelope-soroban-auth-with-delegates-empty.toml`](xdr/transaction-envelope/p27-xdr-transaction-envelope-soroban-auth-with-delegates-empty.toml) | xdr | — | The same credentials with an empty delegate vector round-trip byte-for-byte. |
| [`xdr/transaction-envelope/p27-xdr-transaction-envelope-soroban-auth-with-delegates-count-exceeds-input.toml`](xdr/transaction-envelope/p27-xdr-transaction-envelope-soroban-auth-with-delegates-count-exceeds-input.toml) | xdr | — | A delegate vector that claims a delegate the bytes do not hold is correctly rejected. |
| [`xdr/transaction-envelope/p27-xdr-transaction-envelope-soroban-auth-with-delegates-truncated.toml`](xdr/transaction-envelope/p27-xdr-transaction-envelope-soroban-auth-with-delegates-truncated.toml) | xdr | — | An envelope that ends inside a delegate signature is correctly rejected. |

A CF-04 structural verification record for each fixture is in
[`evidence/records/`](evidence/records/).

## How the fixtures were produced and checked

- The bytes come from the official Stellar CLI (`stellar xdr decode` and
  `stellar xdr encode`), starting from the crate-produced envelope in
  `protocol-28/`. They were not assembled by hand. The three structures involved
  (`SorobanAddressCredentials`, `SorobanDelegateSignature` and
  `SorobanAddressCredentialsWithDelegates`) were read at the `stellar-xdr`
  `v27.0` tag and are the ones the CLI used; each fixture header cites the line
  numbers.
- The official CLI accepts and re-encodes each round-trip fixture identically and
  rejects both decode-failure fixtures.
- The repository's independent codec (`tests/xdr_codec.py`, which is not the
  official crate) decodes and re-encodes each round-trip fixture byte for byte
  and rejects both decode-failure fixtures.
  `tests/test_pack_protocol_27.py` runs that check.

## What this pack does not cover

- **No live-network assertion.** Nothing here was submitted to or observed on
  any network. The fixtures say the bytes are well formed under the Protocol 27
  XDR definitions; they do not say a Protocol 27 network accepts the
  authorization or that its signatures verify.
- **No host-function behavior.** CAP-0071-01 also adds the
  `delegate_account_auth` and `get_delegated_signers_for_current_auth_check`
  host functions and the `ENVELOPE_TYPE_SOROBAN_AUTHORIZATION_WITH_ADDRESS`
  signature payload. These fixtures cover the credential structures only: no
  signature payload is built or checked and no `__check_auth` delegation is
  exercised.
- **Only the `InvokeContract` authorization function.** The create-contract
  authorization function arms are still unsupported by the repository's codec.
- **Synthetic values.** All payload bytes are fixed placeholders; no key is
  used.

## Relationship to `protocol-28/`

`protocol-28/` is the pack with the broadest coverage in this repository. The
Protocol 27 fixtures reuse its crate-produced envelope as their starting point.
