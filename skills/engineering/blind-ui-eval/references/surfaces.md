# Multi-Surface UI Ergonomics & Driver Reference

Every UI surface imposes different physical constraints, input devices, viewing distances, and failure modes. Use this matrix to configure `ui_probe.py`, `browser_audit.mjs`, native drivers, and persona briefings for the exact surfaces your product ships on.

---

## 1. `web-desktop` (Desktop Web, PWA, Electron, Tauri)

- **Viewports**: `1440x900` (primary), `1280x720` (laptop), `1024x768` (narrow split-screen / 200% zoom equivalent).
- **Input modalities**: Precision pointer (mouse/trackpad) + full keyboard (`Tab`, `Shift+Tab`, `Enter`, `Space`, `Escape`, arrow keys, `Cmd/Ctrl+K`).
- **Ergonomic budgets**:
  - Horizontal overflow: `0px` (`scrollWidth <= innerWidth`).
  - Interactive pointer target minimum: `24x24px` (WCAG 2.2 AA `2.5.8`).
  - Body text minimum: `14px` (recommended `16px`).
  - Visible `:focus-visible` indicator on every focusable control.
  - Zero console errors, zero uncaught page errors, zero unexpected HTTP `4xx`/`5xx` API or asset requests.
- **Driver**: Playwright (`chromium`, `webkit`, `firefox`) via `scripts/browser_audit.mjs --surfaces web-desktop`.
- **Signature P0/P1 defects**: Keyboard focus trapped in modals/drawers, invisible focus outlines (`outline: none` without replacement), unlabelled icon buttons, broken links / 404 assets, hydration mismatches, silent error swallowing on form submit, leaked secrets or stack traces in client responses.

---

## 2. `web-mobile` (Mobile Web, Responsive PWA, Tablet)

- **Viewports**:
  - `390x844` (iPhone portrait, `deviceScaleFactor: 3`, `hasTouch: true`, `isMobile: true`)
  - `360x800` (compact Android portrait)
  - `844x390` (mobile landscape - catches fixed headers/modals taller than the screen)
  - `768x1024` (tablet portrait)
- **Input modalities**: Direct finger touch (no hover!), virtual on-screen keyboard (~40% viewport height), pinch-zoom (must NEVER be disabled via `user-scalable=no` or `maximum-scale=1`).
- **Ergonomic budgets**:
  - Horizontal overflow: `0px`.
  - Touch target minimum: `44x44px` (Apple HIG / WCAG AAA; hard warning below `36px`), minimum `8px` spacing between adjacent destructive/primary buttons.
  - Form `<input>` / `<textarea>` / `<select>` font size: `>= 16px` (prevents iOS Safari involuntary auto-zoom on focus).
  - Viewport height: prefer `100dvh` / `svh` over `100vh` so bottom bars are not clipped by browser chrome or virtual keyboards.
  - Safe-area insets: `viewport-fit=cover` + `env(safe-area-inset-bottom)` on sticky bottom CTAs.
- **Driver**: Playwright mobile emulation (Chromium + WebKit) via `scripts/browser_audit.mjs --surfaces web-mobile`.
- **Signature P0/P1 defects**: Horizontal scroll caused by wide tables/code blocks/URLs, actions accessible only via `:hover` (unreachable on touch), modals clipped off-screen in landscape, sticky cookie/nav bar covering the primary submit button, `user-scalable=no` blocking low-vision zoom.

---

## 3. `native-mobile` (iOS, Android, Expo, React Native, Flutter)

- **Form factors**: Phone (`390x844` / `412x915`) + Tablet (`820x1180`), Light & Dark mode, **Dynamic Type / Font Scale `200%`**, notch / Dynamic Island / system navigation bar.
- **Input modalities**: Touch, iOS edge-swipe / Android system Back button, VoiceOver / TalkBack accessibility tree, deep links (Universal Links / App Links), OS permission prompts (Notifications, Camera, Contacts, Biometrics).
- **Ergonomic budgets**:
  - Touch targets: `>= 44x44pt` (iOS HIG) / `>= 48x48dp` (Material 3).
  - Every interactive element exposes a human-readable `accessibilityLabel` / `contentDescription` and accurate `accessibilityRole`.
  - Zero clipped or overlapping text at `200%` Dynamic Type / font scale.
  - Offline / airplane mode and background->foreground resume preserve in-progress drafts and show explicit retry states.
- **Drivers (cloud-first, strictly zero `testID` usage)**:
  - **NEVER boot local Xcode Simulators or Android AVDs by default on a dev laptop** (they consume 8-16 GB RAM and thrash CPU/disk). Run Expo and native mobile blind evals on **cloud emulators / device farms**:
    - **Expo EAS Workflows (recommended for Expo/RN)**: run `.eas/workflows/` cloud simulator/emulator builds + Maestro E2E flows (`eas workflow:run <workflow.yml>`) using visible text & accessibility labels only.
    - **Maestro Cloud**: `maestro cloud --api-key "$MAESTRO_CLOUD_API_KEY" --app-file <app.ipa|app.apk> <flows-dir>` (hosted iOS Simulator & Android Emulator in the cloud; returns screenshots, accessibility hierarchy, and video).
    - **Firebase Test Lab / AWS Device Farm / BrowserStack App Automate**: upload `.apk`/`.ipa` build artifacts and run blind accessibility/UI flows remotely.
    - **GitHub Actions cloud runners**: run headless conformance/eval suites and Maestro on `macos-15` / `ubuntu-latest` CI runners instead of the local machine.
  - **Local opt-in only** (only when explicitly requested by the user on a dedicated machine): `xcrun simctl` / `idb ui describe-all` (iOS) or `adb shell uiautomator dump` (Android) without reading `testID` / `resource-id`.
  - **Web-side pre-flight** (`ui_probe.py probe --surfaces native-mobile`): automatically checks `/.well-known/apple-app-site-association` and `/.well-known/assetlinks.json` for deep-link continuity.
- **Signature P0/P1 defects**: Permission denial bricking a screen with no Settings deep-link or fallback, keyboard covering the submit button (`KeyboardAvoidingView` missing), cold-boot deep link dropping the target route after login, untranslated native system prompts, broken Android hardware/gesture Back stack.

---

## 4. `watch` (Smartwatch: Apple Watch / watchOS, Wear OS)

- **Form factors**:
  - Rectangular (watchOS 45mm/49mm): `198x242pt` / `205x251pt`
  - Circular (Wear OS): `227x227dp` (`454x454px`) - **4 corners are physically clipped by the circular bezel** (visible radius `R = min(W, H) / 2`).
- **Input modalities**: Digital Crown / rotating bezel vertical scroll, coarse single-finger tap (`>= 44pt` full-width pill buttons), wrist-raise glance (**<= 5 seconds** comprehension budget), voice dictation / quick canned replies, haptics.
- **Ergonomic budgets**:
  - Glanceability: primary status + single next action readable in under 5 seconds without scrolling horizontally.
  - Circular safe area: no text or tap target placed outside the inscribed circle (corners `distance(center, corner) > R` are clipped on Wear OS).
  - Target height: `>= 44pt`, full-width stacked buttons preferred (never 3+ side-by-side tiny icons).
  - High contrast on pure black (`#000000`) OLED background for outdoor sunlight & Always-On Display legibility.
  - Zero complex forms or password entry on the wrist (must hand off to phone companion or use paired auth).
- **Drivers (cloud-first)**:
  - **Cloud CI / Device Farms (recommended)**: run watchOS / Wear OS tests on GitHub Actions `macos-15` / EAS Workflows / Firebase Test Lab / BrowserStack rather than booting local simulators on a laptop.
  - **Web companion / prototype**: `scripts/browser_audit.mjs --surfaces watch` tests both `205x251` rectangular and `227x227` circular-bezel clipping + target sizing.
  - **Local opt-in only**: `xcrun simctl` (Apple Watch simulator) or Android Wear OS AVD + `adb shell uiautomator dump`.
- **Signature P0/P1 defects**: Circular bezel slicing off top/bottom buttons or labels, truncated 1-word status with no way to read full context, asking user to type credentials on a 45mm screen, failing silently when phone/LTE is temporarily offline instead of queueing actions.

---

## 5. `tv` (Smart TV / 10-Foot Living-Room UI: tvOS, Android TV, Fire TV, WebOS, Tizen, Console)

- **Form factors**: `1920x1080` (1080p) and `3840x2160` (4K), viewed from **3 meters (10 feet)** away.
- **Safe area (5% overscan)**: Keep all text, navigation, and interactive chrome inside the inner 90% title-safe rectangle (`96px` left/right margin, `54px` top/bottom margin on `1920x1080`).
- **Input modalities**: **5-way D-pad remote ONLY** (`ArrowUp`, `ArrowDown`, `ArrowLeft`, `ArrowRight`, `Enter`/`Select`, `Back`/`Escape`, media keys). **NO mouse pointer, NO hover, NO touch, NO physical keyboard.**
- **Ergonomic budgets**:
  - Focus clarity at 3m: unmistakable visual focus state (high-contrast border >= 3px, scale-up, or elevation) on the single currently focused element at all times.
  - Spatial navigation completeness: every interactive element reachable via D-pad arrows, zero focus traps, `Back` always returns cleanly up the stack (and prompts before exiting the app at root).
  - Typography at 10 feet: body text `>= 24px` (hard fail `< 18px`), headings `>= 32px`, high contrast against dark living-room background.
  - Zero forced password typing on remote: sign-in MUST offer **QR code / second-screen / OAuth Device Authorization Grant (`RFC 8628`)**!
- **Drivers (cloud-first)**:
  - **Playwright 10-foot harness**: `scripts/browser_audit.mjs --surfaces tv` renders at `1920x1080`, disables mouse interaction during navigation checks, verifies 5% overscan clipping, checks `< 24px` text ratio, and runs D-pad/keyboard focus traversal.
  - **Cloud CI / Device Farms (recommended for native TV)**: run tvOS / Android TV / Fire TV suites on cloud macOS runners, BrowserStack, or AWS Device Farm instead of local simulators.
  - **Local opt-in only**: Apple TV Simulator (`xcrun simctl`) or Android TV (`adb shell input keyevent DPAD_UP/DOWN/LEFT/RIGHT/CENTER/BACK`).
- **Signature P0/P1 defects**: Focus disappears into an off-screen element or invisible container, carousel cannot navigate back to sidebar, primary actions only clickable by mouse, login requires typing an email + 20-char password with a remote, text cut off by TV overscan.

---

## 6. `spatial` (VR / AR / MR Headsets: Apple Vision Pro / visionOS, Meta Quest / Horizon OS, Android XR, WebXR)

- **Form factors**: Floating spatial window (`1280x720` default at `~1.5m` distance) or immersive 3D / `360deg` stereo viewport over live **camera passthrough** (bright white daylight rooms AND dim dark rooms).
- **Input modalities**: **Eye-gaze + finger pinch**, direct hand poke (near field), 6DoF VR controller raycast, voice dictation. No 1px mouse precision; extended overhead reaching causes **"gorilla arm" fatigue**.
- **Ergonomic budgets**:
  - Angular target size: `>= 60pt` (`~2 degrees` visual angle at `1.5m`, hard fail `< 44pt`) to absorb natural eye-tracking jitter.
  - Inter-target spacing: `>= 16pt` gap between adjacent interactive targets to prevent accidental neighbor pinches.
  - Passthrough legibility: translucent/glass panels must maintain `>= 4.5:1` contrast when composited over BOTH a pure white (`#FFFFFF`) and pure black (`#000000`) backdrop.
  - Comfort & motion safety: honor `prefers-reduced-motion`, zero involuntary camera movement, zero head-locked HUD text glued to the user's face, zero rapid high-contrast flashing (>3 Hz).
  - Zero hover-only micro-tooltips that disappear on gaze saccade; clear gaze-highlight feedback before pinch confirmation.
- **Drivers (cloud-first)**:
  - **WebXR / Spatial Web**: `scripts/browser_audit.mjs --surfaces spatial` checks `1280x720` gaze-target sizes (`>= 60px`), inter-target spacing (`>= 16px`), glass/backdrop contrast over light & dark backdrops, `prefers-reduced-motion` support, and `Permissions-Policy` `xr-spatial-tracking` hygiene.
  - **Cloud CI / Remote XR Runners (recommended for native XR)**: run visionOS Xcode Cloud / GitHub Actions `macos-15` builds or remote Quest device-farm runners rather than booting heavy local XR simulators on a developer workstation.
  - **Local opt-in only**: Xcode visionOS Simulator (`xcrun simctl`) or Meta Quest `adb` + XR screenshot capture.
- **Signature P0/P1 defects**: Dense `28px` desktop toolbar crammed into a headset window (impossible to gaze-pinch reliably), transparent glass text unreadable against a sunny room passthrough, modal spawning behind the user or occluded by another panel, involuntary camera sweep causing motion sickness, broken virtual keyboard / voice fallback.
