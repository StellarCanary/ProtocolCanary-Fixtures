# Protocol 27

Protocol 27 ("Zipper") is implemented by Stellar Core 27.x, Stellar RPC
27.x, Soroban host 27.x, and the corresponding `stellar-xdr` and
`soroban-sdk` releases. Its Protocol-version-specific changes are two
Soroban authorization CAPs:

```text
Protocol 27
    |
    ├── CAP-0071-01  (authentication delegation for custom accounts)
    └── CAP-0071-02  (address-bound SOROBAN_CREDENTIALS_ADDRESS_V2)
```

Both are described in the
[Stellar Zipper, Protocol 27 Upgrade Guide](https://stellar.org/blog/foundation-news/stellar-zipper-protocol-27-upgrade-guide).

## CAP-0071-01: authentication delegation for custom accounts

**What changed.**
[CAP-0071-01](https://github.com/stellar/stellar-protocol/blob/master/core/cap-0071-01.md)
makes delegation of authentication from a custom (smart-contract) account to
another address a first-class protocol feature. It adds two host functions —
`delegate_account_auth` and `get_delegated_signers_for_current_auth_check` —
and a new credential type,
`SOROBAN_CREDENTIALS_ADDRESS_WITH_DELEGATES`, whose signature payload uses the
new `ENVELOPE_TYPE_SOROBAN_AUTHORIZATION_WITH_ADDRESS` envelope that explicitly
binds the payload to the top-level account address.

**What this pack tests.** The credential structure only: a Soroban
`TransactionEnvelope` carrying `SOROBAN_CREDENTIALS_ADDRESS_WITH_DELEGATES`
credentials round-trips byte for byte with one nested delegate and with none,
and two malformed delegate vectors are rejected. Each fixture was produced with
the official Stellar CLI and checked by the repository's independent codec.

**What it does not test.** The two host functions, the
`ENVELOPE_TYPE_SOROBAN_AUTHORIZATION_WITH_ADDRESS` signature payload and
`__check_auth` delegation. This repository adds no fixture that merely asserts
a host-function existence from the CAP text, and none of these was observed on
a network.

**Source.**
[CAP-0071-01](https://github.com/stellar/stellar-protocol/blob/master/core/cap-0071-01.md)
and the
[Stellar Zipper, Protocol 27 Upgrade Guide](https://stellar.org/blog/foundation-news/stellar-zipper-protocol-27-upgrade-guide).

## CAP-0071-02: address-bound Soroban credentials (V2)

**What changed.**
[CAP-0071-02](https://github.com/stellar/stellar-protocol/blob/master/core/cap-0071-02.md)
adds `SOROBAN_CREDENTIALS_ADDRESS_V2`, a credential type that uses the same
`ENVELOPE_TYPE_SOROBAN_AUTHORIZATION_WITH_ADDRESS` payload introduced in
CAP-0071-01. Unlike the existing `SOROBAN_CREDENTIALS_ADDRESS`, the V2 payload
explicitly includes the signer's address, closing a narrow cross-account replay
window that required both shared private keys across accounts and an invocation
payload that does not otherwise bind the signer address.

**What this pack tests.** The credential structure only: a Soroban
`TransactionEnvelope` carrying `SOROBAN_CREDENTIALS_ADDRESS_V2` credentials
round-trips byte for byte. V2 has the payload of the existing
`SOROBAN_CREDENTIALS_ADDRESS` arm under a new discriminant (2), so the fixture
is the Protocol 28 address fixture with that one change, produced with the
official Stellar CLI.

**What it does not test.** That the signature payload binds the signer's
address. That is host behavior, and no fixture here builds or verifies a
signature payload or observes a network.

**Source.**
[CAP-0071-02](https://github.com/stellar/stellar-protocol/blob/master/core/cap-0071-02.md)
and the
[Stellar Zipper, Protocol 27 Upgrade Guide](https://stellar.org/blog/foundation-news/stellar-zipper-protocol-27-upgrade-guide).

## What this pack does not cover, generally

- **Any live-network assertion.** Every fixture in this repository that makes a
  live-network claim records exactly when and against which endpoint it was
  verified in its header comment. The Protocol 27 fixtures make none.
- **Signature payloads and host functions.** See the two sections above.
- **The create-contract authorization function arms**, which the repository's
  independent codec does not implement.

## Relationship to `protocol-28/`

`protocol-28/` is the canonical, verified pack in this repository. Protocol 28
was verified first because its changes include two new top-level XDR types that
are directly observable through the XDR surface `Protocol-Canary`'s `canary-xdr`
crate already supports, plus a live RPC identity check and a Soroban simulation
smoke test that were straightforward to verify live against testnet.

The Protocol 27 fixtures reuse the crate-produced Soroban envelope of
`protocol-28/` as their starting point and change only the credentials.
