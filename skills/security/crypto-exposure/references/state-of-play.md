# State of play (reviewed 2026-12-05)

Re-check every line here when this file is more than 30 days old, or as soon as the labs,
the NSA or NIST name the affected algorithm. Tags: **confirmed** (said by the source
itself), **reported** (cited by multiple secondary sources), **probable** (a reading shared
by named experts, not confirmed), **unknown**.

## What was said

| Date | Who | What | Tag |
|---|---|---|---|
| 2026-11-30 | Anthropic | Four papers on a quantum attack against module lattices (the math under ML-KEM and ML-DSA), with Lean 4 formalizations. Galactic: slower than known attacks at real sizes, needs a quantum computer nobody can build. | confirmed, no practical threat |
| 2026-12-02 | NSA (advisory "Immediate Actions to Push Toward Post-Quantum", with ONCD and CISA) | Six immediate actions: inventory and flag DSA, every elliptic curve other than P-384 or P-521 for ECDH or ECDSA, EdDSA, deprecated DH groups, pairing-based crypto; move TLS to TLS 1.3 + PQC hybrid; verify roots at RSA 3072+ or P-384; prioritize PKI/code signing and hardware/firmware roots of trust; triage un-upgradable assets. Cites recent frontier AI-lab disclosures. | reported (quoted by Valsorda and CSO; the PDF returns 403 to automated fetches) |
| 2026-12-02 / 04 | Filippo Valsorda | Reads it as "256-bit elliptic curves (P-256 and Curve25519/X25519/Ed25519) are likely broken or significantly weaker than we thought", probably by a classical attack, maybe barely practical. Priority: post-quantum confidentiality now, post-quantum authentication "went from a later thing to a now thing". RSA 3072 or P-384 only as a stopgap. | probable |
| 2026-12-03 | Chrome Security & Microsoft Edge | Plan to stop trusting CA keys using ECDSA P-256 on 2027-03-15 (full-page interstitial; Edge/WebView2 aligned). Leaf keys not covered, migration encouraged. Turn on X25519MLKEM768. | confirmed |
| 2026-12-03 | Tailscale | 1.106 adds an ML-KEM-768 exchange on top of WireGuard between peers on 1.106+; control plane still X25519. | confirmed |
| 2026-12-04 | GitHub (Git Systems team, community discussion 214623) | `ssh-mldsa44-ed25519` not accepted yet for authentication or signing, "technical limitations", no date. | confirmed |
| 2026-12 | `age` 1.4.0 / `rage` 0.13.0 | `age` 1.4.0 switches default key generation to ML-KEM-768+X25519 hybrid and warns on classical X25519 `age1...` recipients; `rage` 0.13.0 adds native ML-KEM hybrid support (`--pq`). | confirmed |
| 2026-12-05 | Anthropic and OpenAI (joint statement) + Big Tech coalition (Amazon, Apple, Cloudflare, Google, Meta, Microsoft, Oracle) | Weaknesses "in some of the cryptography that protects the internet", found while testing unreleased models, "in the underlying mathematics", reported to the US government. Algorithms not named, methods not published. NIST post-quantum standards not affected. Not an immediate threat to the public. Anthropic, OpenAI and Cloudflare pulled their own PQ migrations forward to 2027 (H1 2027 for Anthropic/OpenAI). Unrelated to the lattice papers. | confirmed |
| 2026-12 | Bruce Schneier (via BleepingComputer) | A reliable source told him P-256 is broken; no details. | unknown |

## Already in place before December

- OpenSSH: `sntrup761x25519-sha512@openssh.com` preferred since 9.0 (2022), `mlkem768x25519-sha256`
  since 9.9 (2024, unsuffixed `sntrup761x25519-sha512` too) and preferred since 10.0 (2025),
  client warning since 10.1, hybrid `ssh-mldsa44-ed25519` keys experimental in 10.4 and on
  by default in 10.6 (2026-10-06). Before 9.9, an unknown name in `KexAlgorithms` aborts
  ssh and sshd (readconf.c, servconf.c).
- TLS: OpenSSL 3.5.0 (2025-04) sends `X25519MLKEM768` by default and supports
  `SecP384r1MLKEM1024`, `SecP256r1MLKEM768`, `MLKEM768`, `MLKEM1024`; Go 1.24, Caddy 2.10,
  Node 22.20 and 24.5 follow; GnuTLS 3.8.9+ supports ML-KEM when built with `leancrypto`/`liboqs`;
  Apple's URLSession and Network.framework since the 26 releases.
- GitHub's SSH server offers `mlkem768x25519-sha256` since 2026-10-14 and accepts
  `ecdsa-sha2-nistp384` keys; new RSA keys must be 3072+ bits since the same day.
- Sigstore / Cosign / Fulcio: published PQC roadmap targeting a separate ML-DSA-rooted
  public instance in mid-2027 (current keyless signing uses ECDSA P-256).

## What this means for a machine

- **Probably weakened**: every 256-bit curve. Key exchange: X25519, ECDH P-256
  (`curve25519-sha256`, `ecdh-sha2-nistp256`, TLS groups X25519 and secp256r1).
  Signatures: Ed25519, ECDSA P-256 (SSH keys, FIDO `-sk` keys, Secure Enclave keys,
  passkeys, JWT ES256 and EdDSA, certificates, Sigstore), secp256k1 (Bitcoin, Ethereum) by
  the same reading. Also explicitly flagged by NSA: DSA, EdDSA (all), pairing-based crypto
  (BLS12-381, BN254), deprecated DH groups, RSA roots below 3072 bits.
- **Not flagged**: RSA 3072+, P-384, P-521 (interim only), ML-KEM and ML-DSA, hybrids
  that include them (`mlkem768x25519-sha256`, `X25519MLKEM768`, `SecP384r1MLKEM1024`,
  `ssh-mldsa44-ed25519`: safe while either half holds), symmetric ciphers (AES-256,
  ChaCha20-Poly1305), hashes (SHA-2, SHA-3), HMAC secrets, password KDFs (Argon2/scrypt).
- **Two threats, two priorities.** Recorded traffic protected by a classical key exchange
  can be decrypted later ("harvest now, decrypt later"): fixed by hybrid key exchange,
  first. Signatures can be forged once a key is broken, and public keys are often public
  (`github.com/<user>.keys`, certificates, blockchains): fixed by new key types, which are
  not deployed everywhere yet, so stopgaps (RSA 3072+, P-384) and short lifetimes matter.
- **Unknown**: the exact algorithms, the cost of the attack per key, whether secp256k1
  is in scope, when details will be published.

## Measured on one Mac (macOS 27.0.1, OpenSSH 10.3p1), 2026-12-05

- `/etc/ssh/crypto.conf -> crypto/apple.conf` holds `KexAlgorithms ^ecdh-sha2-nistp256`
  and is included by both `ssh_config.d/100-macos.conf` and `sshd_config.d/100-macos.conf`.
  Its header says it favours "higher-performance FIPS algorithms" (inference: a FIPS
  choice, as in the DISA STIG for macOS that pins `ecdh-sha2-nistp256`).
- `ssh -G github.com` starts with `ecdh-sha2-nistp256`; a connection to GitHub negotiated
  `ecdh-sha2-nistp256`. Forcing `-o KexAlgorithms=mlkem768x25519-sha256`: GitHub accepts it.
- With `-o 'KexAlgorithms=^mlkem768x25519-sha256,sntrup761x25519-sha512,sntrup761x25519-sha512@openssh.com'`
  (same precedence as `~/.ssh/config`): the effective list starts with
  `mlkem768x25519-sha256` and the connection to GitHub negotiates `mlkem768x25519-sha256`.
- `openssl s_client -groups X25519MLKEM768` accepted by api.anthropic.com, api.vercel.com,
  sentry.io, api.openai.com, oauth2.googleapis.com; refused by github.com, api.github.com,
  api.machines.dev (Fly.io), registry.npmjs.org, api.stripe.com. Services change: measure,
  do not copy this list.

## Sources (read 2026-12-05)

- https://www.anthropic.com/news/joint-statement-cryptography
- https://www.bleepingcomputer.com/news/security/anthropic-openai-confirm-flaws-in-cryptography-securing-the-internet/
- https://words.filippo.io/nsa-advisory/
- https://www.csoonline.com/article/4256210/nsa-urges-immediate-post-quantum-shift-after-ai-labs-report-cryptography-breakthroughs.html
- https://media.defense.gov/2026/Dec/01/2004039413/-1/-1/0/CSA_Immediate_Actions_Push_Toward_PQC.PDF (403 to automated fetches)
- https://www.thoughtworks.com/en-us/insights/blog/security/anthropic-cryptography-papers-breakthrough-panic
- https://blog.google/security/keeping-https-connections-safe-in-chrome/
- https://ctlogs.dev/blog/post-quantum-tls-certificates
- https://github.com/orgs/community/discussions/214623
- https://github.blog/changelog/2026-09-22-security-improvements-for-ssh
- https://lists.mindrot.org/pipermail/openssh-unix-dev/2026-October/042798.html
- https://www.openssh.org/pq.html
- https://man.openbsd.org/ssh_config
- https://www.openssh.org/releasenotes.html (release-9.9, 10.0, 10.1, 10.4, 10.6)
- https://openssl-library.org/news/openssl-3.5-notes
- https://go.dev/doc/go1.24
- https://nodejs.org/dist/index.json
- https://nginx.org/en/docs/http/ngx_http_ssl_module.html
- https://github.com/caddyserver/caddy/releases/tag/v2.10.0
- https://gnupg.org/
- https://age-encryption.org/
- https://sigstore.dev/
- https://support.apple.com/en-us/122756
- https://developer.apple.com/videos/play/wwdc2025/314/
- https://tailscale.com/blog/pqc-key-exchange
