---
name: crypto-exposure
description: Find what on a machine, its servers and its projects still relies on 256-bit elliptic curves (P-256, X25519, Ed25519, secp256k1), pairing-based crypto, legacy DH/DSA or a classical key exchange, after the December 2026 NSA advisory and the Anthropic/OpenAI disclosure, then fix it in order with the user's consent - post-quantum SSH key exchange (including the macOS crypto.conf trap that puts ecdh-sha2-nistp256 first), updates, targeted secret rotation, server TLS (1.3 + ML-KEM) and sshd, certificates (Chrome/Edge P-256 CA distrust on 2027-03-15), keys (hybrid ML-DSA, Secure Enclave P-256 trap, FIDO -sk trade-off), file encryption (GnuPG 2.5, age 1.4/sops), code (safe token-only scan for JWT ES256/EdDSA, TLS pinning, webhooks, SIWE, passkeys, Sigstore) and wallets. Read-only audit script for macOS and Linux. Use when someone asks whether their machine is at risk from the elliptic-curve or quantum news, what to do after the NSA advisory, whether Ed25519 or P-256 is broken, how to rotate SSH keys or secrets, or how to prepare a server or a project for post-quantum. Triggers on "post-quantum", "quantum-safe", "NSA advisory", "P-256 broken", "Ed25519 broken", "harvest now decrypt later", "ML-KEM", "mlkem768x25519", "X25519MLKEM768", "rotate my secrets", "is my machine at risk", "risque quantique", "post-quantique".
compatibility: macOS and Linux. python3 (3.9+), ssh and ssh-keygen; OpenSSL 3.5+ for the TLS checks (brew install openssl@3 on macOS). The script is read-only and changes nothing. Windows is not covered.
metadata: {"version":"1.1.1","updated":"2026-12-05","author":"gwendall","openclaw":{"requires":{"bins":["python3","ssh"]},"emoji":"lock"}}
---

# crypto-exposure - get off weak elliptic curves, machine by machine

In December 2026 the NSA told everyone to inventory and flag DSA, EdDSA, pairing-based
crypto, deprecated DH groups, RSA roots below 3072 bits and every elliptic curve other than
P-384 and P-521, and Anthropic and OpenAI said their models found weaknesses in "some of
the cryptography that protects the internet". Nobody has named the algorithm. The reading
shared by cryptographers (Valsorda; Schneier relays an unconfirmed source on P-256) is that
256-bit curves are weakened, probably by a classical attack. This skill measures what a
machine still depends on and walks the user through the fixes, most valuable first, without
changing anything on its own.

**Not at risk from this news:** symmetric encryption (AES-256, ChaCha20-Poly1305), hashes
(SHA-256/512, SHA-3), HMAC secrets (JWT HS256, Stripe/GitHub webhooks), password KDFs
(Argon2, scrypt, bcrypt), password manager vaults (symmetric), and NIST post-quantum
hybrids (`X25519MLKEM768`, `SecP384r1MLKEM1024`, `mlkem768x25519-sha256`,
`ssh-mldsa44-ed25519`).

## First: is this page still current?

`updated` above is the date of the facts. If today is more than 30 days later, or if the
labs, the NSA or NIST have named the affected algorithm since, search for the news, re-read
the sources in [references/state-of-play.md](references/state-of-play.md) and tell the user
what changed before advising. Present "probable" as probable: never promise "safe".

## The fast path

```bash
python3 scripts/crypto_exposure.py local            # this machine, offline
python3 scripts/crypto_exposure.py local --probe    # + which services your tokens go to take post-quantum TLS
python3 scripts/crypto_exposure.py tls example.com api.example.com:8443   # servers: PQ TLS 1.3 + CA chain
python3 scripts/crypto_exposure.py ssh myserver [other]                   # what ssh negotiates (no login)
python3 scripts/crypto_exposure.py github <user>    # the public SSH keys of a GitHub account
python3 scripts/crypto_exposure.py scan ./my-repo   # safe token-only code scan (no full lines or secrets)
```

`local` reads: OpenSSH version, `~/.ssh/config` (following `Include` files for `Match exec`
and legacy per-host kex), effective `KexAlgorithms` (`ssh -G`), macOS `/etc/ssh/crypto.conf`,
local `sshd` status, effective `sshd -G` kex and active host keys, key types in `~/.ssh`,
SSH certificate Signing CAs (`ssh-keygen -Lf`), the agent and `authorized_keys` (via
`ssh-keygen -l`, public parts only), git signing and GnuPG key algorithms (even when
`gpg-agent` is stopped, skipping expired/revoked keys), TLS libraries of openssl, python,
node, curl and go, `age`/`rage` and Tailscale versions, which credential files exist (stat
only, never opened), and desktop/CLI wallet paths. Each finding is `ACT`, `CHECK`, `OK` or
`INFO`, with the section of [references/fixes.md](references/fixes.md) to read.

## The plan, in order

1. **SSH key exchange** (`ssh-client-kex`). One line at the top of `~/.ssh/config` (below
   any per-host legacy `KexAlgorithms` exceptions), where `ssh -G` shows a classical name
   first. On macOS that is every Mac: Apple's `crypto.conf` makes ssh use
   `ecdh-sha2-nistp256` even with servers that support `mlkem768x25519-sha256`. `local`
   prints the line built from `ssh -Q kex` (keeping `sntrup761x25519-sha512@openssh.com`
   for 9.0-9.8 servers): an unknown name makes ssh before 9.9 (Ubuntu 24.04, Debian 12,
   RHEL 9, older macOS) refuse to start. The client's order decides the key exchange; a `^`
   line in `sshd_config` changes nothing.
2. **Updates** (`update`, `tls-clients`, `vpn`). OS, OpenSSH, OpenSSL 3.5+, browsers,
   Go 1.24+, Node 22.20+ or 24.5+, Python linked to OpenSSL 3.5+, GnuTLS 3.8.9+ (with PQC
   backend), `age` 1.4+ / `rage` 0.13+, Tailscale 1.106+: hybrid key exchange comes with them.
3. **Secrets** (`secrets`). Rotate long-lived tokens first where the service still takes
   only classical TLS (`local --probe` names them), and shorten lifetimes: a new token sent
   over the same classical channel is recorded the same way. Remember macOS Keychain tokens.
4. **Servers you run** (`sshd`, `servers`, `certs`). TLS 1.3 + hybrid TLS groups on web
   servers and proxies (nginx, Caddy, HAProxy, Apache, Envoy, Cloudflare), a strict sshd
   list once every client is ready, and certificates from a CA without a P-256 key before
   2027-03-15 (Chrome and Edge). Audit private PKI / Kubernetes CAs too.
5. **Keys & file encryption** (`keys`, `hybrid-keys`, `gpg`). Hybrid keys
   (`ssh-keygen -t mldsa44-ed25519`) between your own machines once both ends run OpenSSH
   10.6; Ed25519 stays for services that accept nothing newer (GitHub as of 2026-12-04),
   P-384 or RSA 3072+ as the stopgap if forgery worries you. Watch the macOS Secure Enclave
   trap (P-256 only) and do not downgrade hardware FIDO `-sk` keys to software keys lightly.
   Move file encryption to `age` 1.4+ / `sops` hybrid recipients or GnuPG 2.5 Kyber subkeys.
6. **Projects** (`projects`). Run `crypto_exposure.py scan <dir>` to inventory JWT
   ES256/EdDSA, TLS curve pinning, `age1` X25519 keys, pairing-based crypto (BLS12-381,
   BN254), Ed25519/ECDSA signatures, X25519 encryption, Sigstore/Cosign, SIWE and passkeys;
   HMAC secrets are not part of the worry.
7. **Wallets** (`wallets`). No fix exists yet: avoid reusing addresses, know which ones
   expose their public key, wait for the wallet's own migration.
8. **Watch** (`watch`). Run `local` again when the algorithm is named.

## An example, one Mac

macOS 27, OpenSSH 10.3p1 (2026-12-05). `local` flagged the `crypto.conf` trap; an ssh
connection to GitHub negotiated `ecdh-sha2-nistp256`. With
`-o 'KexAlgorithms=^mlkem768x25519-sha256,sntrup761x25519-sha512,sntrup761x25519-sha512@openssh.com'`
(a command-line option wins over every file; the same line at the top of `~/.ssh/config`
wins over the system files, since ssh keeps the first value it reads), it negotiated
`mlkem768x25519-sha256`. Then `local --probe` sorts the credential files it finds: tokens
for services that refuse post-quantum TLS go first in the rotation.

## Rules for the agent

- The audit is read-only. Change one thing at a time: show the exact diff, keep a dated
  copy of the file, get a yes, then run the same probe again and quote before and after.
- Never open, print, copy or upload a private key body, a token, a `.env` file or a seed
  phrase, and never ask for a seed phrase. Key types come from public keys only; `scan` and
  code searches print matched tokens only and skip `.env*`, `*.pem`, `*.key`, `*.p12`,
  `*.pfx`, `*.jks` and `secrets*`.
- `ssh` probes connect without logging in and switch off ProxyJump, ProxyCommand and
  RemoteCommand; both `local` and `ssh` inspect `~/.ssh/config` (and its `Include` files)
  for `Match exec` first and skip running `ssh`/`ssh -G` until the user has inspected it
  (then `--allow-match-exec`).
- Write only algorithm names that `ssh -Q kex` (or `ssh -Q key`) lists on that machine,
  in `ssh_config` and `sshd_config` alike: before 9.9 an unknown name stops ssh, and stops
  sshd from starting. Never put such a line in a config synced to other machines.
- On clients keep the classical fallbacks (the `^` form), and keep any existing per-host
  legacy `KexAlgorithms` blocks above `Host *` so they are not shadowed. A strict server
  list only on a server the user controls, after its logs show no classical clients, with
  `sshd -t` first and a second session kept open until a new login works.
- Never remove the only way in: add the new key, log in with it, then remove the old one.
- Logins, 2FA and payment screens during a rotation are the user's. The agent lists what to
  rotate and where, then checks that the old credential is revoked.
- Windows, phones and routers are out of scope: say so instead of guessing.
