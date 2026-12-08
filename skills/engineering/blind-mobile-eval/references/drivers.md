# Mobile Simulator Drivers (Cloud-First)

## Primary Driver: Expo EAS Cloud Simulator + `agent-device` (Recommended)

Runs a real cloud iOS Simulator or Android Emulator on Expo EAS infrastructure without consuming local Mac RAM/CPU.

### 1. Obtain a Fresh Simulator Artifact (Build FIRST, Start Session LAST)
Check if a finished `sim` build already matches the current `apps/mobile` commit/fingerprint:

```bash
cd apps/mobile
npx --yes eas-cli@latest build:list --platform ios --buildProfile sim --limit 3 --json --non-interactive
```

If none matches current source, trigger a simulator build (unsigned, no Apple credentials prompt):

```bash
npx --yes eas-cli@latest build --platform ios --profile sim --non-interactive
```

### 2. Start Cloud Simulator Session (Bounded Duration)
Always clear `.env.eas-simulator` before starting so stale session IDs never mask a new session:

```bash
printf '# managed by eas-cli\n' > .env.eas-simulator
npx --yes eas-cli@latest simulator:start \
  --platform ios \
  --type agent-device \
  --max-duration-minutes 25 \
  --non-interactive
```

Confirm live readiness (`IN_PROGRESS` + `remoteConfig`):

```bash
for i in $(seq 1 40); do
  S=$(npx --yes eas-cli@latest simulator:get --json --non-interactive 2>/dev/null || true)
  echo "$S" | grep -q '"status": *"IN_PROGRESS"' && echo "$S" | grep -q remoteConfig && { echo "LIVE"; break; }
  echo "$S" | grep -qE '"status": *"(STOPPED|ERRORED)"' && { echo "BOOT_FAILED"; exit 1; }
  sleep 10
done
```

### 3. Install Fresh & Drive Strictly Blind (No `testID`)
Use `install-from-source` so the cloud VM downloads the EAS `.tar.gz` directly:

```bash
exec_ad() { npx --yes eas-cli@latest simulator:exec npx agent-device@latest "$@"; }

exec_ad install-from-source "$EAS_SIM_ARTIFACT_URL" --platform ios
exec_ad open "$BUNDLE_ID" --platform ios
# Start device/network log capture immediately so 429s, 5xx, and JS errors are recorded
exec_ad logs start || true
exec_ad screenshot /tmp/$RUN_TAG/screenshots/01-launch.png
exec_ad snapshot -i > /tmp/$RUN_TAG/snapshots/01-launch.txt

# Navigate strictly via visible accessibility refs or labels (NEVER testID):
exec_ad press @e3
exec_ad press 'label="Chats"'
exec_ad fill @e7 "Hello from a blind test!"
exec_ad scroll down
exec_ad gesture swipe left

# Inspect runtime logs & network activity:
exec_ad logs > /tmp/$RUN_TAG/logs/device_logs.txt
exec_ad network > /tmp/$RUN_TAG/logs/network.txt
```

**Important `agent-device` notes:**
- The tap verb is **`press`**, NOT `tap`.
- `snapshot -i` on iOS takes ~5-20s — wait cleanly for it.
- Keep `.env.eas-simulator` gitignored (it holds a temporary session token).

### 4. Mandatory Stop & Billing Cleanup (ALWAYS Run in `finally`)

```bash
npx --yes eas-cli@latest simulator:stop --non-interactive || true
printf '# managed by eas-cli\n' > .env.eas-simulator
```

---

## Fallback Driver: Local iOS Simulator / Android Emulator (Explicit Opt-In Only)

Only use when the user explicitly requests a local simulator and sufficient free RAM is confirmed:
- iOS: `xcrun simctl boot <udid>`, `xcrun simctl install booted <App.app>`, `xcrun simctl launch booted <bundleId>`, `xcrun simctl io booted screenshot <out.png>`, or local `npx agent-device@latest` without `eas simulator:exec`.
- Android: `adb install -r <app.apk>`, `adb shell monkey -p <pkg> 1`, `adb exec-out screencap -p > <out.png>`, `adb shell uiautomator dump`.
