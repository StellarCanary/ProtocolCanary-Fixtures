# Upstream version matrix

Upstream release versions and pinned tags for Protocol 27, Protocol 28,
Protocol 29, and the first Protocol 30 Testnet identity fixture, including Stellar Core,
Stellar RPC, Stellar Horizon and the Soroban host environment. A public
release tag alone does not establish a live network protocol version.

This page is for people. The same information as data, for tooling, is in
[`upstream-matrix.json`](../upstream-matrix.json), described by
[`schemas/upstream-matrix.json`](../schemas/upstream-matrix.json). A test
(`tests/test_upstream_matrix_docs.py`) checks that every release on this page
falls inside the range that file records.

## Where this comes from

- **Versions and dates:** the Stellar developer documentation's
  [Software versions](https://developers.stellar.org/docs/networks/software-versions)
  page, read on 2026-10-15 for the Protocol 28/29 baselines. Protocol 30
  release versions were checked on 2026-11-04 against the
  [Bell Upgrade Guide](https://stellar.org/blog/developers/bell-protocol-30-upgrade-guide)
  and the upstream GitHub release tags. Protocol 27
  releases were read from the Software versions page on 2026-12-24.
- **Commits:** upstream release tags were resolved using `git ls-remote`
  and GitHub's Git API. Lightweight tags point directly to commits, while
  annotated tags must be peeled to their commit objects. Stellar RPC's
  `v30.0.0` tag is annotated and was peeled to its commit.
- **Repository names:** Stellar RPC is `stellar/stellar-rpc` (the project was
  formerly `soroban-rpc`, and `stellar/soroban-rpc` redirects to it). Stellar
  Horizon is `stellar/stellar-horizon`; releases up to `horizon-v24.0.0` live in
  `stellar/go`. The Soroban host environment is `stellar/rs-soroban-env`.

The upstream major version tracks the protocol version: every release listed
here for Protocol N is `N.x`.

## Network passphrases

| Network | Passphrase |
|---|---|
| Testnet | `Test SDF Network ; September 2015` |
| Futurenet | `Test SDF Future Network ; October 2022` |
| Mainnet | `Public Global Stellar Network ; September 2015` |

The passphrase is part of what a transaction signature covers, so a transaction
built for one network is not valid on another. Mainnet is listed for
completeness; the fixtures in this repository are checked against Testnet.

## Protocol 27

The Zipper protocol upgrade includes CAP-0071; XDR definitions are `v27.0`.
Releases are as listed by the Software versions page, read on 2026-12-24.
The pack in [`protocol-27/`](../protocol-27/) covers XDR credential structures
only and makes no live-network claim.

### Testnet

Released to Testnet on 2026-06-18.

| Component | Release | Commit |
|---|---|---|
| Stellar Core | `v27.0.0` | [`7696c069`](https://github.com/stellar/stellar-core/commit/7696c069d720fb450caeae940769b0a78a157363) |
| Stellar RPC (`soroban-rpc`) | `v27.0.0` | [`1d4c6b9e`](https://github.com/stellar/stellar-rpc/commit/1d4c6b9e6552921bd87df92f2824c1a2841d40be) |
| Stellar Horizon | `v27.0.0` | [`338710d6`](https://github.com/stellar/stellar-horizon/commit/338710d61f7057cd160ca26c0112cef32db9fdcd) |
| Soroban host environment (`rs-soroban-env`) | `v27.0.0` | [`b03d2563`](https://github.com/stellar/rs-soroban-env/commit/b03d2563f3a08d51095a19bdbb6d90364b8ce04a) |

### Mainnet

Released to Mainnet on 2026-07-08.

| Component | Release | Commit |
|---|---|---|
| Stellar Core | `v27.1.0` | [`3589a696`](https://github.com/stellar/stellar-core/commit/3589a696b0d4ef5a2cf2124e349c671d71886d9c) |
| Stellar RPC (`soroban-rpc`) | `v27.1.1` | [`7e712815`](https://github.com/stellar/stellar-rpc/commit/7e712815319140618b9be8cf0846701a6f9a2cbe) |
| Stellar Horizon | `v27.0.1` | [`9e268e1d`](https://github.com/stellar/stellar-horizon/commit/9e268e1de0bb002b51d303791a760a9e4bbb23ed) |
| Soroban host environment (`rs-soroban-env`) | `v27.0.1` | [`58e274d6`](https://github.com/stellar/rs-soroban-env/commit/58e274d6c7669e9c4c52fca4d26d8420d534088b) |

## Protocol 28

Protocol 28 introduces CAP-0083, CAP-0085 and CAP-0086; XDR definitions are
`v28.0`.

### Testnet

Released to Testnet on 2026-08-27.

| Component | Release | Commit |
|---|---|---|
| Stellar Core | `v28.0.0` | [`a9b86132`](https://github.com/stellar/stellar-core/commit/a9b8613218e141ddb89d621e5f04d4c75a149d36) |
| Stellar RPC (`soroban-rpc`) | `v28.0.0` | [`e29c911f`](https://github.com/stellar/stellar-rpc/commit/e29c911f2a720e2bf05028014c00492450547ccc) |
| Stellar Horizon | `v28.0.0` | [`8be4ddda`](https://github.com/stellar/stellar-horizon/commit/8be4ddda1e1cffc1a8f0ad98e37a95c25df45f95) |
| Soroban host environment (`rs-soroban-env`) | `v28.0.1` | [`7a7629cf`](https://github.com/stellar/rs-soroban-env/commit/7a7629cfef0328881497d60089f9b8acf202a495) |

### Mainnet

Released to Mainnet on 2026-09-16.

| Component | Release | Commit |
|---|---|---|
| Stellar Core | `v28.0.1` | [`947aad84`](https://github.com/stellar/stellar-core/commit/947aad8413c189d85504acf72207e85eeda9b021) |
| Stellar RPC (`soroban-rpc`) | `v28.0.1` | [`273f19e4`](https://github.com/stellar/stellar-rpc/commit/273f19e4fcb183b568948bd2b810abfe87150a9c) |
| Stellar Horizon | `v28.0.1` | [`a70eb47f`](https://github.com/stellar/stellar-horizon/commit/a70eb47f76985d372de3e59f4d75c7f8542752f7) |
| Soroban host environment (`rs-soroban-env`) | `v28.0.2` | [`5061e9c4`](https://github.com/stellar/rs-soroban-env/commit/5061e9c40ce6fc74ade9b9b3b49465b0cf7fdccb) |

## Protocol 29

Protocol 29 is a security-focused release that fixes vulnerabilities in Stellar
Core. It introduces no new CAPs, and XDR definitions stay at `v28.0`, so there
is no CAP to cite for a Protocol 29 fixture (see
[`protocol-29-rpc-observations.md`](protocol-29-rpc-observations.md)).

### Testnet

Released to Testnet on 2026-09-29.

| Component | Release | Commit |
|---|---|---|
| Stellar Core | `v29.0.0` | [`a9d72b0c`](https://github.com/stellar/stellar-core/commit/a9d72b0cac3a89ebbcf926af449ac73089e0f8f7) |
| Stellar RPC (`soroban-rpc`) | `v29.0.0` | [`8a401697`](https://github.com/stellar/stellar-rpc/commit/8a40169717723697e430c1e51c21ef0bf244ecda) |
| Stellar Horizon | `v29.0.0` | [`c9e48b64`](https://github.com/stellar/stellar-horizon/commit/c9e48b645f0777f19135109d3de5c46160cea737) |
| Soroban host environment (`rs-soroban-env`) | `v29.0.0` | [`a721944b`](https://github.com/stellar/rs-soroban-env/commit/a721944b5a4ea830a4bf5c2dbb8dbe8c1e1354c5) |

### Mainnet

Released to Mainnet on 2026-10-01. The software is the same as on Testnet.

| Component | Release | Commit |
|---|---|---|
| Stellar Core | `v29.0.0` | [`a9d72b0c`](https://github.com/stellar/stellar-core/commit/a9d72b0cac3a89ebbcf926af449ac73089e0f8f7) |
| Stellar RPC (`soroban-rpc`) | `v29.0.0` | [`8a401697`](https://github.com/stellar/stellar-rpc/commit/8a40169717723697e430c1e51c21ef0bf244ecda) |
| Stellar Horizon | `v29.0.0` | [`c9e48b64`](https://github.com/stellar/stellar-horizon/commit/c9e48b645f0777f19135109d3de5c46160cea737) |
| Soroban host environment (`rs-soroban-env`) | `v29.0.0` | [`a721944b`](https://github.com/stellar/rs-soroban-env/commit/a721944b5a4ea830a4bf5c2dbb8dbe8c1e1354c5) |

## Protocol 30

The Bell protocol upgrade includes CAP-0084, CAP-0087 and CAP-0088.
The official
[Bell Upgrade Guide](https://stellar.org/blog/developers/bell-protocol-30-upgrade-guide)
lists the stable Protocol 30 infrastructure releases. The live Testnet check
on November 4, 2026 confirmed `getVersionInfo.protocolVersion = 30`;
see [`protocol-30/`](../protocol-30/) for captured responses and verification
records. This is RPC identity evidence, **not** coverage of Protocol 30
XDR, smart-contract behavior or transactions.

### Testnet

Activated after the November 3, 2026 Testnet vote.

| Component | Release | Commit |
|---|---|---|
| Stellar Core | `v30.0.0` | [`0e49751a`](https://github.com/stellar/stellar-core/commit/0e49751aa9ddf892302cca02cea7f3f5d97df9f1) |
| Stellar RPC (`soroban-rpc`) | `v30.0.0` | [`13e53516`](https://github.com/stellar/stellar-rpc/commit/13e53516633c3ce1281c7edbacb607107d3a4e55) |
| Stellar Horizon | `v30.0.0` | [`b3ff4119`](https://github.com/stellar/stellar-horizon/commit/b3ff4119cc99ebcc8048334f5ec64e78c16d1666) |
| Soroban host environment (`rs-soroban-env`) | `v30.0.0` | [`0c99950e`](https://github.com/stellar/rs-soroban-env/commit/0c99950e96128beba3319aa96b116646ce974e69) |

These commits were resolved from upstream `v30.0.0` GitHub tag refs on
November 4, 2026. The Stellar RPC tag is annotated and was peeled to
its commit. The upstream tags describe public software releases; they
do not prove which exact binaries are running on every Testnet node.

**Mainnet is not listed under Protocol 30.** Its upgrade vote is scheduled
for November 23, 2026. No Mainnet activation or live compatibility is
claimed.

## A node's reported build is not always the tag's commit

`getVersionInfo` and `captiveCoreVersion` report the commit a node was built
from, and for Protocol 29 that is not the commit the public tag points at.
On 2026-10-09 both public RPC endpoints in
[`protocol-29-rpc-observations.md`](protocol-29-rpc-observations.md) reported:

| Reported | Value | Relation to the `v29.0.0` tag above |
|---|---|---|
| Stellar RPC `version` | `29.0.0-b2b701685c79aee17fe4eb22dbd08a5dfd11594d` | The commit does not exist in `stellar/stellar-rpc`, so it cannot be compared with the tag. |
| Stellar Core `captiveCoreVersion` | `stellar-core 29.0.0 (4eb83337380a29ad0907f4e32196ce97b8dc7649)` | An ancestor of the tag: the tag `v29.0.0` is one commit after it. |

Compare the release (`29.0.0`), not the commit hash, when checking a node
against this page. The commits above identify what each public release is.

## Refreshing this page

When a new protocol or release ships:

1. Read the Software versions page above and record its date.
2. Resolve each tag to its commit and add it:

   ```bash
   git ls-remote https://github.com/stellar/stellar-core.git refs/tags/v29.0.0
   ```

   Do this for each component's repository listed above.
3. Update [`upstream-matrix.json`](../upstream-matrix.json) and, for a new
   protocol, the `required` list in
   [`schemas/upstream-matrix.json`](../schemas/upstream-matrix.json).
4. Run `python3 -m unittest discover tests`; the documentation test fails when
   a release falls outside the matrix.
