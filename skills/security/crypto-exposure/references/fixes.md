# Fixes, one section per finding id

Every change: show the diff, keep a dated copy (`cp ~/.ssh/config ~/.ssh/config.bak-$(date +%Y%m%d)`),
get a yes, then run the same probe again and quote before and after.

## ssh-client-kex

Put a post-quantum hybrid first in the ssh client, machine by machine, where `ssh -G` shows
a classical name first, with the line `local` prints for that machine. OpenSSH reads
`~/.ssh/config` before `/etc/ssh/ssh_config` and keeps the first value it finds for each
option, so a line at the top of the user file wins over the system one (macOS
`crypto.conf` included).

```
# top of ~/.ssh/config, before any other Host block
Host *
  KexAlgorithms ^mlkem768x25519-sha256,sntrup761x25519-sha512
```

- **Only names that `ssh -Q kex` prints on that machine.** Before 9.9 ssh aborts on an
  unknown name ("Bad SSH2 KexAlgorithms", then "terminating"), and git over ssh with it,
  even inside a `Host` block that does not match. `mlkem768x25519-sha256` and the
  unsuffixed `sntrup761x25519-sha512` arrived in 9.9: on 8.5 to 9.8 the only safe name is
  `sntrup761x25519-sha512@openssh.com`. `local` prints the right line for the machine.
- **Is the line needed at all?** Upstream OpenSSH 9.0+ already puts a hybrid first. Add it
  where `ssh -G` shows a classical name first (macOS, a vendor or old config), not
  everywhere. Never sync one `~/.ssh/config` with this line to machines on older OpenSSH
  (dotfiles repos): it breaks ssh there. `Match version` (10.0+) cannot guard it, older
  clients abort on that keyword too.
- `^` moves these to the head of the default list and keeps the classical ones as
  fallbacks for old servers. Do not pin a strict list on a client: you lose future default
  changes.
- Proof: `ssh -G github.com | grep '^kexalgorithms'` starts with `mlkem768x25519-sha256`,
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
- Turn automatic updates on everywhere; browsers already negotiate X25519MLKEM768.

## tls-clients

What an HTTPS client offers depends on its TLS library.

- OpenSSL 3.5.0+ sends X25519MLKEM768 and X25519 key shares by default. LibreSSL does not
  (Apple's `/usr/bin/curl`, `/usr/bin/openssl`, the system `python3` on macOS).
- Apple: URLSession and Network.framework offer X25519MLKEM768 by default since macOS and
  iOS 26 (Safari and most apps); SecureTransport never will. Test: `nscurl --tls-diagnostics https://host`.
- Go 1.24+ (`crypto/tls` default when `CurvePreferences` is nil). Node 22.20+, 24.5+ and 26
  bundle OpenSSL 3.5 and keep its defaults (Node 20 never did). Python keeps the defaults
  of the OpenSSL it links unless code calls `set_ecdh_curve()`, which narrows to one group.
- An explicit curve or group list in code or config replaces the default and drops the
  hybrid: search for `ecdhCurve`, `CurvePreferences`, `set_ecdh_curve`, `ssl_ecdh_curve`.
- Scripts that send secrets: run them with a client linked to OpenSSL 3.5+ (Homebrew
  `curl`, `python3` and `node` builds that report OpenSSL 3.5+), Go 1.24+.
- Check: `node -p process.versions.openssl`, `python3 -c 'import ssl; print(ssl.OPENSSL_VERSION)'`,
  `curl -V | head -1`, `go version`.

## secrets

Rotation limits how long a recorded credential is worth anything; it does not stop a
recording of the new one if it travels the same classical channel. So:

1. `local --probe` lists the credential files on the machine and whether the service each
   one is sent to accepts post-quantum TLS. Rotate first the long-lived ones whose service
   refused it, then the rest.
2. Prefer short lifetimes over rotation by hand: fine-grained tokens with an expiry, OIDC
   or SSO sessions for clouds and CI, deploy keys per repository.
3. Also rotate what was ever pasted into a chat, a ticket or a log, and database passwords
   and API keys in `.env` files that crossed the network.
4. The user does the logins and 2FA. The agent then checks the old credential is revoked
   (the service's token list, `gh auth status`, a call with the old token that must fail).

## sshd

The client's order decides the key exchange (RFC 4253, 7.1), so a `^` line in
`sshd_config` changes nothing. The only server-side lever is a strict list that refuses
classical clients, once every client that logs in is ready.

1. Find classical clients first. OpenSSH 10.6 brought `WarnWeakCrypto` to sshd, which
   "will log when the client uses a key agreement scheme that is not post-quantum safe"
   (10.6 release notes); on older servers, `LogLevel DEBUG1` logs each `kex: algorithm:`.
   Think beyond laptops: CI runners, deploy tools, paramiko, Go `x/crypto/ssh`, PuTTY,
   Windows OpenSSH, backup jobs.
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

TLS on servers you run: offer the hybrid group, keep X25519 as the fallback.

- nginx: the default `ssl_ecdh_curve auto;` uses OpenSSL's list, so nginx linked to OpenSSL
  3.5+ (`nginx -V 2>&1 | grep -i openssl`) already offers the hybrid. An explicit list from
  an old hardening guide replaces it: `ssl_ecdh_curve X25519MLKEM768:X25519:prime256v1:secp384r1;`.
- Caddy 2.10+ offers x25519mlkem768 by default: leave `curves` unset.
- Go and Node servers: the client rules above apply to servers too.

Hosted platforms decide for you: measure with `crypto_exposure.py tls <host>` and move the
traffic that carries secrets to endpoints that accept X25519MLKEM768.

## certs

Chrome plans to stop trusting chains with a CA key on ECDSA P-256 on 2027-03-15. A
90-day certificate issued after 2026-12-15 by such a CA is still valid on that date.

- Check: `crypto_exposure.py tls <host>` flags a P-256 CA in the chain the server sends
  (roots are usually not sent; no P-256 root sat above the issuing CAs counted by ctlogs.dev).
- Affected issuers (ctlogs.dev, November 2026): Google Trust Services WE1 to WE5,
  ZeroSSL ECC DV SSL CA 2, Cloudflare TLS Issuing ECC CA 3 and 4, Sectigo E36 and E40,
  Amazon ECDSA 256 intermediates, Apple Public Server ECC CAs, DigiCert RapidSSL, GeoTrust
  and Thawte TLS ECC CA G1. Let's Encrypt signs ECDSA leaves from P-384 intermediates and
  RSA leaves from RSA ones.
- Fix: reissue from a CA without a P-256 key (Let's Encrypt, an RSA chain, a P-384 chain).
  On Cloudflare, choose the CA of the edge certificate or check that it rotated.
- Leaf keys are not covered but Google encourages moving off P-256: `certbot --key-type rsa
  --rsa-key-size 3072` or `--key-type ecdsa --elliptic-curve secp384r1`.

## keys

- Public keys are public (`github.com/<user>.keys`, `authorized_keys` on shared servers):
  a broken curve lets anyone forge from them. Hybrid keys are the fix where accepted.
- GitHub (2026-12-04): no hybrid keys yet; its server already offers `mlkem768x25519-sha256`
  (since 2026-10-14). New RSA keys must be 3072 bits or more since 2026-10-14; it also
  accepts `ecdsa-sha2-nistp384`. If Ed25519 forgery worries you before GitHub ships hybrids,
  add a P-384 key (`ssh-keygen -t ecdsa -b 384`) or an RSA 4096 key (`ssh-keygen -t rsa -b 4096`),
  pin it with `IdentityFile` and `IdentitiesOnly yes`, and register it twice if it also
  signs commits (authentication key and signing key).
- Hardware keys: `ecdsa-sk` is always P-256 and `ed25519-sk` is Ed25519. They resist theft
  and phishing; trading them for a software RSA key is a real trade-off, not a free win.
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

- GnuPG 2.5.16+ (the 2.5 series is the stable one) has composite Kyber (ML-KEM) plus ECC
  encryption keys: a new key with `gpg --quick-gen-key 'Name <you@example.org>' pqc`, or a
  new encryption subkey on an existing key with `gpg --quick-add-key <FPR> kyber768_cv25519 encr`.
- Encryption only: no post-quantum signatures in GnuPG yet, and the format is LibrePGP's,
  which other OpenPGP tools may not read. Publish the new subkey before people encrypt to it.
- Signing keys on Ed25519 stay until signatures exist; RSA 3072+ is the interim if needed.

## vpn

- Tailscale 1.106+ adds an ML-KEM-768 exchange on top of WireGuard when both peers run
  1.106+, and falls back silently otherwise; the control plane is still X25519. Update
  every node.
- Plain WireGuard: Curve25519 only, plus an optional pre-shared key for post-quantum
  resistance (`wg genpsk`, then `PresharedKey = <key>` on both peers), shared out of band.

## projects

Search the code (outside `node_modules` and vendored folders):

```bash
rg -n -o -i 'ES256K?|EdDSA|Ed25519|secp256k1|secp256r1|prime256v1|P-256|ECDSA|ECDH|X25519|curve25519|tweetnacl|libsodium|noble/curves|@noble/ed25519|elliptic' \
  --glob '!**/node_modules/**' --glob '!**/vendor/**' --glob '!**/*.lock' \
  --glob '!**/.env*' --glob '!**/*.pem' --glob '!**/*.key' --glob '!**/*.p12' --glob '!**/secrets*'
```

`-o` prints the match, not the line: a `.env` or config line such as
`ED25519_SIGNER_SECRET=...` would otherwise land in the transcript. Without ripgrep:
`grep -rnoiE '<same pattern>' . --exclude-dir=node_modules --exclude-dir=vendor --exclude='.env*' --exclude='*.pem' --exclude='*.key'`.

| Found | What to do |
|---|---|
| JWT signed ES256 or EdDSA | Plan the switch: RS256 with a 3072+ key as the interim, ML-DSA when your library and verifiers support it. Keep short token lifetimes. |
| JWT HS256, webhooks with HMAC (Stripe, GitHub) | Symmetric: not part of this worry. |
| A provider's Ed25519 or ECDSA signature you verify (Discord interactions, some webhooks) | Their key, their migration: note it and watch their changelog. |
| X25519 or ECDH encryption you designed (libsodium box, end-to-end messages, files) | Move to a hybrid with ML-KEM; data encrypted today is the harvest-now target. |
| SIWE, wallet signatures (secp256k1) | Inherent to the chain: see `wallets`, keep a second factor for anything valuable. |
| Passkeys and WebAuthn (ES256 is the common algorithm) | Nothing to deploy yet; keep a recovery path and follow the platform vendors. |
| SSH deploy keys, CI signing keys | Same as `keys` and `hybrid-keys`. |

## wallets

No migration exists yet for Bitcoin or Ethereum. What helps meanwhile:

- A Bitcoin address of a hashed type (P2PKH `1...`, P2WPKH `bc1q...`) hides its public key
  until it spends; Taproot (`bc1p...`) and P2PK show it from the start. Do not reuse an
  address after spending from it.
- An Ethereum account that has sent a transaction has an effectively public key.
- Solana and other chains whose address is an Ed25519 public key expose it from the first day.
- Never paste a seed phrase into a site, a chat or an agent. Follow the wallet maker's own
  migration guidance when it comes.

## watch

Run `crypto_exposure.py local` again when the algorithm is named, after an OS update, and
monthly until then. Re-read [state-of-play.md](state-of-play.md) first if it is stale.
