# Hermetic Provision / Cleanup / Audit Harness Contract

Keep blind evaluation safe on staging or production by enforcing strict tag isolation, spend bounds, and verifiable cleanup.

## 1. Run Tag Convention

Generate one tag per run:
```bash
RUN_TAG="blind_$(openssl rand -hex 4)"
```

Every synthetic entity created during the run MUST embed `RUN_TAG`:
- User / account ID (Mode A): `eval_${RUN_TAG}_<persona>`
- Email / handle (Mode A): `eval+${RUN_TAG}+<persona>@example.invalid`
- Key / token labels: `${RUN_TAG}:<persona>`
- Resource names / webhook URLs / descriptions: include `${RUN_TAG}`
- Local agent working directory: `/tmp/${RUN_TAG}/<persona>`

## 2. Choose Provisioning Mode

### Mode A: Disposable Accounts (Preferred when you have admin/staging access)

Write an idempotent `provision` script that:
1. Creates 5 isolated accounts (3 funded with small balance + low daily cap, 2 at `$0` balance).
2. Mints one disposable API key per persona.
3. Writes a local JSON manifest to `/tmp/${RUN_TAG}/manifest.json` (`chmod 600`) containing `{ runTag, createdAt, accounts: [{ persona, entityId, keyId, key, startingBalanceUsd }] }`.
4. Prints only the manifest path and redacted summary to stdout (never dump full keys into shared CI/chat logs).

Remote execution pitfall (SSH / Fly / Docker):
- Passing inline JS/Python containing `\n` or quotes through `ssh -C` or `fly ssh console -C` frequently mangles escapes.
- Encode the remote script as base64, decode to `/tmp/${RUN_TAG}_op.<ext>`, execute, and `rm -f` in the same command:
  ```bash
  B64=$(base64 < script.ts | tr -d '\n')
  fly ssh console --app "$APP" -C "sh -c 'echo $B64 | base64 -d > /tmp/${RUN_TAG}.ts && bun /tmp/${RUN_TAG}.ts; rc=\$?; rm -f /tmp/${RUN_TAG}.ts; exit \$rc'"
  ```

### Mode B: Scoped Zero-Spend Token + Baseline Snapshot (Live APIs without admin DB access)

When testing a live API using your own account without backend admin scripts:
1. Mint a short-lived (e.g. 1 hour) scoped token that explicitly **excludes** spending, irreversible writes, DNS/production mutations, and secret-reading scopes.
2. Snapshot **every mutable collection** before the run into `/tmp/${RUN_TAG}/baseline.json` (`chmod 600`), recording **both resource IDs and mutable status fields** (for example, an existing `cancelled` order or disabled webhook that a probing agent could reactivate).
3. Leave at least one persona completely **unauthenticated** (`--no-auth-personas`) so the public discovery surface is tested with zero credentials.

## 3. Bundled Local Sandbox Helper (`scripts/harness.py`)

Use `scripts/harness.py` (Python 3 stdlib only) to manage local sandboxes and aggregation for any API:

```bash
# 1. Create isolated sandboxes and 0600 .env.local files (reads secret from env, never prints it)
python3 scripts/harness.py init \
  --out "/tmp/${RUN_TAG}" \
  --tag "$RUN_TAG" \
  --personas vibe-coder,cold-start-python,prod-architect,security-auditor,dx-critic \
  --env-var API_KEY \
  --secret-env TARGET_API_KEY \
  --no-auth-personas dx-critic

# Optional: pass per-persona credentials from a 0600 Mode A manifest JSON instead of --secret-env:
#   --manifest "/tmp/${RUN_TAG}/accounts.json"

# 2. After agents finish (and remote cleanup finishes), wipe local secrets & verify 0 secret files remain
python3 scripts/harness.py teardown --out "/tmp/${RUN_TAG}" --keep-reports

# 3. Generate Markdown scorecard + redacted, severity-sorted findings summary
python3 scripts/harness.py summarize --out "/tmp/${RUN_TAG}" --report "/tmp/${RUN_TAG}/summary.md"
```

## 4. `cleanup` Contract (Idempotent)

Inputs: `<runTag>` (required; refuse empty or wildcard tags).

Responsibilities (safe to re-run):
1. Revoke all keys/tokens belonging to `${RUN_TAG}`.
2. **Mode A**: delete all resources created by `eval_${RUN_TAG}_*` (projects, webhooks, jobs, messages, usage/ledger rows, accounts) and print exact deleted row counts per table.
3. **Mode B**: diff live collections against `baseline.json` - delete every resource created after baseline **and** restore any pre-existing resource whose status changed during the run.
4. Run `python3 scripts/harness.py teardown --out "/tmp/${RUN_TAG}" --keep-reports` to wipe `.env.local`, `manifest.json`, and `baseline.json` while keeping sanitized `REPORT.json` / `REPORT.md`.

## 5. Mandatory Post-Run Zero-Residue Audit

Immediately after `cleanup`, run an independent **read-only** check asserting:
- `0` accounts or tokens matching `%${RUN_TAG}%`
- `0` leftover synthetic resources or dangling foreign keys
- Exact baseline count and status match on every pre-existing collection (Mode B)
- `0` secret files remaining under `/tmp/${RUN_TAG}`
- Exit non-zero if any check fails.

Never declare an eval round complete until this audit prints clean zero-residue output.
