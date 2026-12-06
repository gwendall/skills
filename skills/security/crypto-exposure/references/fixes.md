# Fixes, one section per finding id

Every change: show the diff, keep a dated copy (`cp ~/.ssh/config ~/.ssh/config.bak-$(date +%Y%m%d)`),
get a yes, then run the same probe again and quote before and after.

## ssh-client-kex

Put a post-quantum hybrid first in the ssh client, machine by machine, where `ssh -G` shows
a classical name first, with the line `local` prints for that machine. OpenSSH reads
`~/.ssh/config` before `/etc/ssh/ssh_config` and keeps the first value it finds for each
option, so a line near the top of the user file wins over the system one (macOS
`crypto.conf` included).

```
# top of ~/.ssh/config (below any per-host legacy KexAlgorithms blocks)
Host *
  KexAlgorithms ^mlkem768x25519-sha256,sntrup761x25519-sha512,sntrup761x25519-sha512@openssh.com
```

- **Only names that `ssh -Q kex` prints on that machine.** Before 9.9 ssh aborts on an
  unknown name ("Bad SSH2 KexAlgorithms", then "terminating"), and git over ssh with it,
  even inside a `Host` block that does not match. `mlkem768x25519-sha256` and the
  unsuffixed `sntrup761x25519-sha512` arrived in 9.9: on 8.5 to 9.8 the only safe name is
  `sntrup761x25519-sha512@openssh.com`. Keeping the `@openssh.com` alias on 9.9+ ensures
  9.0-9.8 servers (Ubuntu 24.04, Debian 12) also negotiate a hybrid ahead of classical kex.
  `local` prints the right line for the machine.
- **Per-host legacy exceptions:** because OpenSSH uses the *first* `KexAlgorithms` it sees,
  if `~/.ssh/config` already has a `Host old-switch` block with a custom `KexAlgorithms`
  line, putting `Host *` above it will shadow that block. Keep per-host legacy exceptions
  above `Host *`, and put `Host *` above everything else (still ahead of `/etc/ssh/ssh_config`).
- **Is the line needed at all?** Upstream OpenSSH 9.0+ already puts a hybrid first. Add it
  where `ssh -G` shows a classical name first (macOS, a vendor or old config), not
  everywhere. Never sync one `~/.ssh/config` with this line to machines on older OpenSSH
  (dotfiles repos): it breaks ssh there. `Match version` (10.0+) cannot guard it, older
  clients abort on that keyword too.
- `^` moves these to the head of the default list and keeps the classical ones as
  fallbacks for old servers. Do not pin a strict list on a client: you lose future default
  changes.
- Proof: `ssh -G github.com | grep -i '^kexalgorithms'` starts with `mlkem768x25519-sha256`,
  and `ssh -v -T git@github.com 2>&1 | grep 'kex: algorithm'` shows it negotiated.
- macOS: do not edit or relink `/etc/ssh/crypto.conf` (Apple owns it, an update can
  restore it, and `fips.conf` is stricter still). The user file is enough for the client.

## update

- macOS: Software Update (OS and Safari), `brew upgrade`. Apple's `/usr/bin/ssh` already
  speaks `mlkem768x25519-sha256` on recent releases; Homebrew `openssh` (10.6+) is only
  needed for hybrid keys (`hybrid-keys`).
- Linux: the distribution's updates. OpenSSH milestones: `sntrup761x25519-sha512@openssh.com`
  preferred by default since 9.0, `mlkem768x25519-sha256` available since 9.9 and preferred
  since 10.0, a client warning on classical key exchange since 10.1 (`WarnWeakCrypto`),
  hybrid `ssh-mldsa44-ed25519` keys on by default since 10.6.
- Turn automatic updates on everywhere; browsers (Chrome, Edge, Firefox, Safari 26+)
  already negotiate X25519MLKEM768.

## tls-clients

What an HTTPS client offers depends on its TLS library.

- **OpenSSL 3.5.0+** sends `X25519MLKEM768` and `X25519` key shares by default (and also
  supports `SecP384r1MLKEM1024`, `SecP256r1MLKEM768`, `MLKEM1024`, `MLKEM768`).
- **LibreSSL** (Apple's `/usr/bin/curl`, `/usr/bin/openssl`, system `/usr/bin/python3` on
  macOS) and **SecureTransport** do not offer ML-KEM.
- **GnuTLS 3.8.8/3.8.9+** supports ML-KEM hybrid groups when built with `liboqs` (3.8.8+)
  or `leancrypto` (3.8.9+) and enabled in the system crypto policy; older GnuTLS does not.
- **Apple:** `URLSession` and `Network.framework` offer `X25519MLKEM768` by default since
  macOS and iOS 26 (Safari and most native apps); SecureTransport never will. Test:
  `nscurl --tls-diagnostics https://host`.
- **Runtimes:** Go 1.24+ (`crypto/tls` default when `CurvePreferences` is nil). Node
  22.20+, 24.5+ and 26 bundle OpenSSL 3.5 and keep its defaults (Node 20 never did). Python
  keeps the defaults of the OpenSSL it links unless code calls `set_ecdh_curve()`. Deno
  (rustls) and Bun (BoringSSL) ship their own stacks — check current release notes.
- An explicit curve or group list in code or config replaces the default and drops the
  hybrid: run `crypto_exposure.py scan <dir>` or search for `ecdhCurve`, `CurvePreferences`,
  `set_ecdh_curve`, `ssl_ecdh_curve`, `SSLOpenSSLConfCmd Curves`.
- Scripts that send secrets: run them with a client linked to OpenSSL 3.5+ (Homebrew
  `curl` at `/opt/homebrew/opt/curl/bin/curl`, Homebrew `python3` and `node` reporting
  OpenSSL 3.5+), or Go 1.24+.
- Check: `node -p process.versions.openssl`, `python3 -c 'import ssl; print(ssl.OPENSSL_VERSION)'`,
  `curl -V | head -1`, `go version`.

## vpn

- **Tailscale 1.106+:** adds an ML-KEM-768 exchange on top of WireGuard when both peers run
  1.106+, and falls back silently otherwise; the control plane is still X25519. Update every
  node.
- **Plain WireGuard:** Curve25519 only, plus an optional symmetric pre-shared key for
  post-quantum confidentiality (`wg genpsk`, then `PresharedKey = <key>` on both peers),
  shared out of band.
- **IPsec / IKEv2:** RFC 9370 adds ML-KEM key exchange (supported in strongSwan 6.0+ and
  modern enterprise gateways); drop `modp1024`/`modp1536`/`modp2048` DH groups.
- **OpenVPN:** link against OpenSSL 3.5+ for PQ TLS control channels, and enable
  `--tls-crypt` or `--tls-crypt-v2` (a static symmetric key protecting the handshake,
  similar to WireGuard's PSK).
- **Consumer VPNs:** Mullvad, Proton VPN and Cloudflare WARP support PQ WireGuard/tunnels —
  verify the post-quantum option is enabled in the client.

## secrets

Rotation limits how long a recorded credential is worth anything; it does not stop a
recording of the new one if it travels the same classical channel. So:

1. `local --probe` lists the credential files on the machine and whether the service each
   one is sent to accepts post-quantum TLS. Rotate first the long-lived ones whose service
   refused it, then the rest.
2. Check **macOS Keychain / Linux Secret Service** too: tools like `gh`, `claude`, and
   `git-credential-osxkeychain` store tokens in the OS keychain rather than plain files,
   but the token still crosses the wire to the same endpoint.
3. Prefer short lifetimes over rotation by hand: fine-grained tokens with an expiry, OIDC
   or SSO sessions for clouds and CI, deploy keys per repository.
4. Also rotate what was ever pasted into a chat, a ticket or a log, and database passwords
   and API keys in `.env` files that crossed the network.
5. The user does the logins and 2FA. The agent then checks the old credential is revoked
   (the service's token list, `gh auth status`, a call with the old token that must fail).

## sshd

The client's order decides the key exchange (RFC 4253, 7.1), so a `^` line in
`sshd_config` changes nothing. The only server-side lever is a strict list that refuses
classical clients, once every client that logs in is ready.

1. Find classical clients first. OpenSSH 10.6 brought `WarnWeakCrypto` to sshd, which
   logs when a client uses a key agreement scheme that is not post-quantum safe; on older
   servers, `LogLevel DEBUG1` logs each `kex: algorithm:`. Think beyond laptops: CI runners,
   deploy tools, paramiko, Go `x/crypto/ssh`, PuTTY, Windows OpenSSH, backup jobs.
2. Check the server's own version: sshd before 9.9 refuses to start on the names below
   (use `sntrup761x25519-sha512@openssh.com` alone on 8.5 to 9.8). A server that does not
   restart after an edit locks out every new login.
3. Then, in a file read before the others (first value wins, files in lexical order):
   ```
   # /etc/ssh/sshd_config.d/00-pq-kex.conf (server on OpenSSH 9.9+)
   KexAlgorithms mlkem768x25519-sha256,sntrup761x25519-sha512,sntrup761x25519-sha512@openssh.com
   ```
   Keep the `@openssh.com` name: it is the only hybrid that OpenSSH 9.0 to 9.8 clients
   offer (Ubuntu 22.04 and 24.04, Debian 12, many CI images).
4. `sudo sshd -t` (it catches a bad name), keep the current session open, reload
   (`sudo systemctl reload ssh` or `sshd`; on macOS sshd starts per connection, so the next
   login reads the file), log in from a second terminal, and only then close the first.
5. Effective list: `sudo sshd -T | grep -i '^kexalgorithms'`, or without root on 9.3+
   `sshd -G | grep -i '^kexalgorithms'` (`-i`: 10.4+ prints mixed case).

## servers

TLS on servers you run: enable **TLS 1.3** (NSA Action #2 — ML-KEM key exchange exists only
in TLS 1.3, never TLS 1.2) and offer a hybrid ML-KEM group while keeping X25519 as the
fallback for older public clients. For internal service-to-service TLS where you control
both ends, enforce TLS 1.3 only.

- **nginx:** the default `ssl_ecdh_curve auto;` uses OpenSSL's list, so nginx linked to
  OpenSSL 3.5+ (`nginx -V 2>&1 | grep -i openssl`) already offers `X25519MLKEM768`. An
  explicit list from an old hardening guide drops it — replace with
  `ssl_ecdh_curve X25519MLKEM768:SecP384r1MLKEM1024:X25519:secp384r1:prime256v1;` and ensure
  `ssl_protocols TLSv1.2 TLSv1.3;` (or `TLSv1.3;` for internal endpoints).
- **Caddy 2.10+:** offers `x25519mlkem768` by default: leave `curves` unset.
- **HAProxy (with OpenSSL 3.5+):** uses OpenSSL's defaults when `ssl-default-bind-curves`
  is unset; if pinned, prepend `X25519MLKEM768:` (`ssl-default-bind-curves X25519MLKEM768:X25519:P-384`).
- **Apache httpd (with OpenSSL 3.5+):** leave `SSLOpenSSLConfCmd Curves` unset to use
  OpenSSL's defaults, or set `SSLOpenSSLConfCmd Curves X25519MLKEM768:X25519:secp384r1`.
- **Envoy / Traefik:** Envoy (BoringSSL) enables `X25519MLKEM768` in current builds when
  `ecdh_curves` is not pinned; Traefik inherits Go's `crypto/tls` (Go 1.24+ offers
  `X25519MLKEM768` when `curvePreferences` is empty).
- **Cloudflare:** edge-to-client already negotiates `X25519MLKEM768`; for edge-to-origin,
  upgrade your origin to OpenSSL 3.5+ so the origin leg is also post-quantum (and check
  Cloudflare Authenticated Origin Pulls / Origin CA).
- **Go and Node servers:** the `tls-clients` rules above apply to servers too.

Hosted platforms decide for you: measure with `crypto_exposure.py tls <host>` and move
traffic that carries secrets to endpoints that negotiate an ML-KEM group.

## certs

Chrome and Microsoft Edge (WebView2 included) plan to stop trusting chains with a CA key on
ECDSA P-256 on 2027-03-15 (full-page interstitial). A 90-day certificate issued after
2026-12-15 by such a CA is still valid on that date.

- Check: `crypto_exposure.py tls <host>` flags P-256 or Ed25519 CAs in the chain the server
  sends (roots are usually not sent; no P-256 root sat above the issuing CAs counted by
  ctlogs.dev) and notes RSA CAs below 3072 bits.
- Affected issuers (ctlogs.dev, November 2026): Google Trust Services WE1 to WE5,
  ZeroSSL ECC DV SSL CA 2, Cloudflare TLS Issuing ECC CA 3 and 4, Sectigo E36 and E40,
  Amazon ECDSA 256 intermediates, Apple Public Server ECC CAs, DigiCert RapidSSL, GeoTrust
  and Thawte TLS ECC CA G1. Let's Encrypt signs ECDSA leaves from P-384 intermediates and
  RSA leaves from RSA ones.
- Fix: reissue from a CA without a P-256 key (Let's Encrypt, an RSA 3072+ chain, a P-384
  chain). On Cloudflare, check the edge certificate CA or switch issuer if stuck on a P-256
  intermediate.
- Leaf keys are not covered by the browser block, but migration off P-256 is encouraged:
  `certbot --key-type rsa --rsa-key-size 3072` or `--key-type ecdsa --elliptic-curve secp384r1`.
- **Private PKI & Kubernetes:** internal CAs (`cert-manager`, `step-ca`, HashiCorp Vault
  PKI, Kubernetes cluster CAs) very commonly default to ECDSA P-256 roots and intermediates.
  Inventory them and stand up P-384 or RSA 3072+ roots now, planning for ML-DSA roots next.

## keys

- Public keys are public (`github.com/<user>.keys`, `authorized_keys` on shared servers):
  a broken curve lets anyone forge from them. Hybrid keys are the fix where accepted.
- GitHub (2026-12-04): no hybrid keys yet; its server already offers `mlkem768x25519-sha256`
  (since 2026-10-14). New RSA keys must be 3072 bits or more since 2026-10-14; it also
  accepts `ecdsa-sha2-nistp384`. If Ed25519 forgery worries you before GitHub ships hybrids,
  add a P-384 key (`ssh-keygen -t ecdsa -b 384`) or an RSA 4096 key (`ssh-keygen -t rsa -b 4096`),
  pin it with `IdentityFile` and `IdentitiesOnly yes`, and register it twice if it also
  signs commits (authentication key and signing key).
- **Hardware FIDO keys (`-sk`):** `ecdsa-sk` is always P-256 and `ed25519-sk` is Ed25519.
  They resist key theft and phishing; trading them for a software RSA key is a real
  trade-off, not a free win.
- **macOS Secure Enclave trap (`Secretive`, `sekey`):** Apple's Secure Enclave only
  supports ECDSA P-256. Keys backed by the Secure Enclave cannot move to P-384, RSA 3072+
  or ML-DSA — treat them with the same hardware-vs-curve trade-off as `-sk` keys.
- **SSH certificates (`*-cert.pub`):** inspect the CA key that signed them (`ssh-keygen -Lf
  <cert>`); rotating user keys without rotating a P-256/Ed25519 SSH CA leaves the CA exposed.
- Git over HTTPS uses the token, not a key: see `secrets`.

## hybrid-keys

Between machines you control, once both ends run OpenSSH 10.6+:

```bash
ssh-keygen -t mldsa44-ed25519          # writes ~/.ssh/id_mldsa44_ed25519(.pub)
ssh-copy-id -i ~/.ssh/id_mldsa44_ed25519.pub user@host
ssh -i ~/.ssh/id_mldsa44_ed25519 -o IdentitiesOnly=yes user@host true
```

- Hybrid host keys: `ssh-keygen -A` on 10.6 creates `/etc/ssh/ssh_host_mldsa44_ed25519_key`.
  Clients still prefer `ssh-ed25519` (the hybrid sits last in the default lists); a 10.6+
  client can prefer it with `HostKeyAlgorithms ^ssh-mldsa44-ed25519-cert,ssh-mldsa44-ed25519`,
  under the same rule as above: never on an older client.
- Keys made with the experimental `@openssh.com` variant (10.4, 10.5) must be regenerated.
- Add the new public key to `authorized_keys`, log in with it, then decide about the old
  one. Keep Ed25519 for services that do not accept hybrids yet.
- macOS: the system ssh-agent is Apple's build; check that `ssh-add -l` lists the hybrid
  key before relying on the agent (Homebrew's `ssh-add` 10.6 knows the type).

## gpg

File and message encryption (harvest-now-decrypt-later targets):

- **`age` / `rage` / `sops`:** `age` v1.4.0 and `rage` v0.13.0 generate post-quantum
  ML-KEM-768+X25519 hybrid keys by default and warn on classical `age1...` X25519 recipients
  (`rage` also supports `--pq=false` and `AGE_PQC_REQUIRED`). Upgrade, generate a new hybrid
  identity, update `.sops.yaml` recipients, and re-encrypt (`sops updatekeys` / re-encrypt
  backups).
- **GnuPG 2.5.16+** (the 2.5 series is the stable one) has composite Kyber (ML-KEM) plus
  ECC encryption keys: a new key with `gpg --quick-gen-key 'Name <you@example.org>' pqc`
  (note: its default primary signing key uses `brainpoolP384r1`, which sits outside the
  NSA's P-384/P-521 list even though its Kyber encryption subkey is post-quantum), or a
  new encryption subkey on an existing key with
  `gpg --quick-add-key <FPR> kyber768_cv25519 encr`.
- GnuPG composite keys are encryption only: no post-quantum signatures in GnuPG yet, and
  the format is LibrePGP's, which other OpenPGP tools may not read. Publish the new subkey
  before people encrypt to it.
- Signing keys on Ed25519 stay until PQ signatures ship; RSA 3072+ is the interim if needed.

## projects

Run the safe, token-only scanner first (skips `.git`, `node_modules`, `vendor`, `dist`,
`build`, `target`, `.venv`, `.env*`, `*.env`, `*.pem`, `*.key`, `*.p8`, `*.p12`, `*.pfx`,
`*.jks`, `*.ppk`, `*.asc`, `*.gpg`, `*.kdbx`, `*.keystore`, `secret*` and never prints
full lines):

```bash
python3 scripts/crypto_exposure.py scan /path/to/repo
```

Fallback with ripgrep (same safety rule: `-o` prints matched tokens only, never full lines):

```bash
rg -n -o -i 'ES256K?|EdDSA|Ed25519|secp256k1|secp256r1|prime256v1|nistp256|P-256|ECDSA|ECDH|X25519|curve25519|ed25519-dalek|tweetnacl|libsodium|pynacl|noble/curves|@noble/ed25519|elliptic|CurvePreferences|ecdhCurve|ecdh_curves|set_ecdh_curve|ssl_ecdh_curve|ssl-default-bind-curves|BLS12[-_]?381|BN254|alt_bn128|sigstore|cosign|fulcio|siwe|webauthn|passkeys?|\bage1[0-9a-z]{58}\b' \
  --glob '!**/.git/**' --glob '!**/node_modules/**' --glob '!**/vendor/**' \
  --glob '!**/dist/**' --glob '!**/build/**' --glob '!**/.next/**' --glob '!**/target/**' --glob '!**/.venv/**' \
  --glob '!**/*.lock' --glob '!**/*.min.js' --glob '!**/.env*' --glob '!**/*.env' --glob '!**/*.env.*' \
  --glob '!**/*.pem' --glob '!**/*.key' --glob '!**/*.p8' --glob '!**/*.p12' --glob '!**/*.pfx' \
  --glob '!**/*.jks' --glob '!**/*.ppk' --glob '!**/*.asc' --glob '!**/*.gpg' --glob '!**/*.kdbx' \
  --glob '!**/*.keystore' --glob '!**/secret*'
```

| Found | What to do |
|---|---|
| JWT signed `ES256` or `EdDSA` | If issuer == verifier (same app/backend), `HS256` (symmetric HMAC) is immune. For asymmetric JWKS / third-party verifiers, switch to `ES384` (P-384) or `RS256`/`PS256` (RSA 3072+) as the interim, then ML-DSA when libraries support it. Keep short token lifetimes. |
| JWT `HS256`, HMAC webhooks (Stripe, GitHub), AES-256, ChaCha20, SHA-2/3, Argon2 | Symmetric / hash: **not at risk** from this advisory. Do not waste effort replacing them. |
| Explicit TLS curve pinning (`CurvePreferences`, `ecdhCurve`, `set_ecdh_curve`, `ssl_ecdh_curve`) | Remove the pin to inherit OpenSSL 3.5+ / Go 1.24+ `X25519MLKEM768` defaults, or prepend `X25519MLKEM768`. |
| X25519 or ECDH encryption you designed (`age1` recipients, `libsodium box`, E2E files/messages) | Move to an ML-KEM hybrid (`age` 1.4+ / X-Wing / HPKE with ML-KEM); encrypted data at rest or in transit today is the harvest-now target. |
| Pairing-based crypto (`BLS12-381`, `BN254`, ZK proofs, threshold BLS) | Explicitly on the NSA flag list: inventory and track upstream PQ migrations (hash/lattice-based). |
| Code & container signing (`Sigstore` / `Cosign` / `Fulcio`) | Currently P-256 ephemeral keys; Sigstore's ML-DSA PQC stack is targeted for mid-2027. Track upgrades and pin digests. |
| A provider's Ed25519 or ECDSA signature you verify (Discord interactions, some webhooks) | Their key, their migration: note it and watch their changelog. |
| SIWE, wallet signatures (`secp256k1`) | Inherent to the chain: see `wallets`, keep a second factor for anything valuable. |
| Passkeys and WebAuthn (`ES256` is the common algorithm) | Nothing to deploy yet; keep a recovery path and follow platform vendors. |
| SSH deploy keys, CI signing keys | Same as `keys` and `hybrid-keys`. |

**Already post-quantum (no action needed):** Signal (PQXDH/SPQR), Apple iMessage (PQ3),
modern browsers (Chrome/Edge/Firefox/Safari 26+ TLS), password manager vaults (symmetric
encryption, though check sync/TLS endpoints).

## wallets

No migration exists yet for Bitcoin or Ethereum. What helps meanwhile:

- A Bitcoin address of a hashed type (P2PKH `1...`, P2WPKH `bc1q...`) hides its public key
  until it spends; Taproot (`bc1p...`) and P2PK show it from the start. Do not reuse an
  address after spending from it.
- An Ethereum account that has sent a transaction has an effectively public key (and
  developer keystores like `~/.foundry/keystores` / `~/.ethereum/keystore` hold secp256k1 keys).
- Solana (`~/.config/solana/id.json`) and other chains whose address is an Ed25519 public
  key expose it from the first day.
- Never paste a seed phrase into a site, a chat or an agent. Follow the wallet maker's own
  migration guidance when it comes.

## watch

Run `crypto_exposure.py local` again when the algorithm is named, after an OS update, and
monthly until then. Re-read [state-of-play.md](state-of-play.md) first if it is stale.
