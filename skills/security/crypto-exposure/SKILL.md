---
name: crypto-exposure
description: Find what on a machine, its servers and its projects still relies on 256-bit elliptic curves (P-256, X25519, Ed25519, secp256k1) or a classical key exchange, after the December 2026 NSA advisory and the Anthropic/OpenAI disclosure, then fix it in order with the user's consent - post-quantum SSH key exchange (including the macOS crypto.conf trap that puts ecdh-sha2-nistp256 first), updates, targeted secret rotation, server TLS and sshd, keys, certificates (Chrome's P-256 CA distrust on 2027-03-15), code (JWT ES256/EdDSA, webhooks, SIWE, passkeys) and wallets. Read-only audit script for macOS and Linux. Use when someone asks whether their machine is at risk from the elliptic-curve or quantum news, what to do after the NSA advisory, whether Ed25519 or P-256 is broken, how to rotate SSH keys or secrets, or how to prepare a server or a project for post-quantum. Triggers on "post-quantum", "quantum-safe", "NSA advisory", "P-256 broken", "Ed25519 broken", "harvest now decrypt later", "ML-KEM", "mlkem768x25519", "X25519MLKEM768", "rotate my secrets", "is my machine at risk", "risque quantique", "post-quantique".
compatibility: macOS and Linux. python3 (3.9+), ssh and ssh-keygen; OpenSSL 3.5+ for the TLS checks (brew install openssl@3 on macOS). The script is read-only and changes nothing. Windows is not covered.
metadata: {"version":"1.0.0","updated":"2026-12-05","author":"gwendall","openclaw":{"requires":{"bins":["python3","ssh"]},"emoji":"lock"}}
---

# crypto-exposure - get off weak elliptic curves, machine by machine

In December 2026 the NSA told everyone to inventory and leave every elliptic curve but
P-384 and P-521, and Anthropic and OpenAI said their models found weaknesses in "some of
the cryptography that protects the internet". Nobody has named the algorithm. The reading
shared by cryptographers (Valsorda; Schneier relays an unconfirmed source on P-256) is that
256-bit curves are weakened, probably by a classical attack. This skill measures what a machine still depends on and walks the user
through the fixes, most valuable first, without changing anything on its own.

## First: is this page still current?

`updated` above is the date of the facts. If today is more than 30 days later, or if the
labs, the NSA or NIST have named the affected algorithm since, search for the news, re-read
the sources in [references/state-of-play.md](references/state-of-play.md) and tell the user
what changed before advising. Present "probable" as probable: never promise "safe".

## The fast path

```bash
python3 scripts/crypto_exposure.py local            # this machine, offline
python3 scripts/crypto_exposure.py local --probe    # + which services your tokens go to take post-quantum TLS
python3 scripts/crypto_exposure.py tls example.com api.example.com   # servers: PQ key exchange + CA chain
python3 scripts/crypto_exposure.py ssh myserver     # what an ssh connection negotiates (no login)
python3 scripts/crypto_exposure.py github <user>    # the public SSH keys of a GitHub account
```

`local` reads: OpenSSH version and the effective `KexAlgorithms` (`ssh -G`), macOS
`/etc/ssh/crypto.conf`, whether port 22 is open, key types in `~/.ssh`, the agent and
`authorized_keys` (via `ssh-keygen -l`, public parts only), git signing and GnuPG key
algorithms, the TLS libraries of openssl, python, node, curl and go, which credential
files exist (stat only, never opened), and desktop wallet folders. Each finding is `ACT`,
`CHECK`, `OK` or `INFO`, with the section of [references/fixes.md](references/fixes.md) to read.

## The plan, in order

1. **SSH key exchange** (`ssh-client-kex`). One line at the top of `~/.ssh/config`, where
   `ssh -G` shows a classical name first. On macOS that is every Mac: Apple's `crypto.conf`
   makes ssh use `ecdh-sha2-nistp256` even with servers that support
   `mlkem768x25519-sha256`. `local` prints the line built from `ssh -Q kex`: the widely
   shared `^mlkem768x25519-sha256,sntrup761x25519-sha512` makes ssh before 9.9 (Ubuntu
   24.04, Debian 12, RHEL 9, older macOS) refuse to start. The client's order decides the
   key exchange; a `^` line in `sshd_config` changes nothing.
2. **Updates** (`update`, `tls-clients`, `vpn`). OS, OpenSSH, OpenSSL 3.5+, browsers,
   Go 1.24+, Node 22.20+ or 24.5+, Python linked to OpenSSL 3.5+, Tailscale 1.106+:
   hybrid key exchange comes with them.
3. **Secrets** (`secrets`). Rotate long-lived tokens first where the service still takes
   only classical TLS (`local --probe` names them), and shorten lifetimes: a new token sent
   over the same classical channel is recorded the same way.
4. **Servers you run** (`sshd`, `servers`, `certs`). Hybrid TLS groups on web servers, a
   strict sshd list once every client is ready, and certificates from a CA without a P-256
   key before 2027-03-15.
5. **Keys** (`keys`, `hybrid-keys`, `gpg`). Hybrid keys (`ssh-keygen -t mldsa44-ed25519`)
   between your own machines once both ends run OpenSSH 10.6; Ed25519 stays for services
   that accept nothing newer (GitHub as of 2026-12-04), P-384 or RSA 3072+ as the stopgap
   if forgery worries you. GnuPG 2.5 adds Kyber encryption subkeys.
6. **Projects** (`projects`). Inventory JWT ES256/EdDSA, Ed25519 or ECDSA signatures,
   X25519 encryption, SIWE and passkeys; HMAC secrets are not part of the worry.
7. **Wallets** (`wallets`). No fix exists yet: avoid reusing addresses, know which ones
   expose their public key, wait for the wallet's own migration.
8. **Watch** (`watch`). Run `local` again when the algorithm is named.

## An example, one Mac

macOS 27.0.1, OpenSSH 10.3p1 (2026-12-05). `local` flagged the `crypto.conf` trap; an ssh
connection to GitHub negotiated `ecdh-sha2-nistp256`. With
`-o 'KexAlgorithms=^mlkem768x25519-sha256,sntrup761x25519-sha512'` (a command-line option
wins over every file; the same line at the top of `~/.ssh/config` wins over the system
files, since ssh keeps the first value it reads), it negotiated `mlkem768x25519-sha256`. `local --probe`
found six credential files; three of their services (GitHub API, Fly.io, Stripe) refused
the post-quantum TLS group, so those tokens went first in the rotation.

## Rules for the agent

- The audit is read-only. Change one thing at a time: show the exact diff, keep a dated
  copy of the file, get a yes, then run the same probe again and quote before and after.
- Never open, print, copy or upload a private key, a token, a `.env` file or a seed
  phrase, and never ask for a seed phrase. Key types come from public keys only; code
  searches print matches (`-o`) and skip `.env`, `*.pem` and `*.key` files.
- `ssh` probes connect without logging in and switch off the user's ProxyJump,
  ProxyCommand and RemoteCommand; `ssh -G` still evaluates `Match exec` lines of the
  user's config, so read them first on a machine you do not know.
- Write only algorithm names that `ssh -Q kex` (or `ssh -Q key`) lists on that machine,
  in `ssh_config` and `sshd_config` alike: before 9.9 an unknown name stops ssh, and stops
  sshd from starting. Never put such a line in a config synced to other machines.
- On clients keep the classical fallbacks (the `^` form). A strict server list only on a
  server the user controls, after its logs show no classical clients, with `sshd -t` first
  and a second session kept open until a new login works.
- Never remove the only way in: add the new key, log in with it, then remove the old one.
- Logins, 2FA and payment screens during a rotation are the user's. The agent lists what to
  rotate and where, then checks that the old credential is revoked.
- Windows, phones and routers are out of scope: say so instead of guessing.
