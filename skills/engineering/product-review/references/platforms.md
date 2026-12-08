# Isolated Platform Capture Recipes

Always test inside an **isolated VM or container** (or isolated `APP_HOME` sandbox when a VM is unavailable) so the host machine's user data, permissions, and installed apps are never polluted.

**Rule of thumb:** Boot **one heavy VM at a time** on a laptop so RAM is never squeezed, capture all screens + assertions + logs for that OS, then shut the VM down cleanly before starting the next OS.

---

## 1. Windows 11 ARM64 (UTM VM `kit-win`)

Uses `scripts/win-lab.sh` (from `gwendall/kit`, UTM + QEMU with null host audio so nothing plays on the host Mac):

1. **Start & isolate:**
   - Start `kit-win` (`scripts/win-lab.sh start`), optionally reset to `kit-win-clean` (`reset`) for a 100% pristine OS state.
   - If macOS Automation TCC blocks UTM (`OSStatus -10004`), NEVER bypass TCC. Report the block clearly, ask the user to grant Automation permission if live Windows capture is required, and tag any fallback WebView2 bundle captures honestly with `--capture preview`.
   - Use a fresh `KIKU_HOME` (e.g. `C:\Users\lab\pr-review\fresh` for cold install, `C:\Users\lab\pr-review\seeded` for power-user journeys).
2. **Real download & install:**
   - Run the public PowerShell installer (`irm https://<domain>/install.ps1 | iex`) or install the public MSI (`msiexec /i <msi> /qn /norestart`).
   - Verify binary location (`%LOCALAPPDATA%\Programs\<App>`), `--version`, `--self-test`, `--status`.
3. **Interactive desktop capture (important!):**
   - SSH sessions on Windows run in Session 0 (no taskbar, no GPU/desktop). Always launch GUI apps and take screenshots inside the interactive desktop session via `scripts/win-lab.sh desktop` + `scripts/win-lab.sh shot <out.png>` (which uses `conhost.exe --headless` scheduled tasks so no terminal window photobombs the screenshot).
   - Toggle Windows light/dark theme via registry (`HKCU:\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize` -> `AppsUseLightTheme`) or app `--theme light|dark`.
4. **Stop VM immediately after capture:** `scripts/win-lab.sh stop`.

---

## 2. Linux Ubuntu 24.04 ARM64 (Tart VM `kit-linux` or Docker + Xvfb)

### Option A: Tart Linux VM (`kit-linux`), preferred for real AppImage / FUSE / systemd / desktop parity
1. Start headless: `tart run kit-linux --no-graphics &` and wait until `tart exec kit-linux true`.
2. **Passwordless file transfer & execution:** Prefer `tart exec -i kit-linux` over SSH (zero password prompt). When streaming source tarballs from macOS into the Linux VM, ALWAYS pass `COPYFILE_DISABLE=1` (and clean `find <dir> -name "._*" -delete`) so macOS AppleDouble `._*` metadata files do not break Tauri `capabilities/*.json` or Rust parsers!
3. Download & run the public Linux installer (`curl -fsSL <domain> | sh`) into a fresh user home or isolated `XDG_DATA_HOME` / `KIKU_HOME` (or build the branch release binary inside the VM for pre-merge PR audits).
4. Verify AppImage extraction / execution, `--version`, `--self-test`, `--status`, and `cargo test`.
5. Capture real GUI windows on a virtual X11 display:
   - Run `xvfb-run -a -s "-screen 0 1440x900x24" ...` (with a lightweight WM like `openbox` or `metacity` + `import -window root` / `scrot` / `ffmpeg -f x11grab`) so WebKitGTK / Tauri / GTK windows render at crisp desktop resolution!
   - Copy screenshots back via `tart exec kit-linux cat <path> > local.png`.
   - Record every step with `--capture live`.
6. Stop VM cleanly: `tart stop kit-linux`.

### Option B: Docker + Xvfb container (when no Tart Linux VM is available)
- Run `ubuntu:24.04` with `xvfb`, `openbox`, `scrot`, `libwebkit2gtk-4.1-0`, `libayatana-appindicator3-1`, `--device /dev/fuse --cap-add SYS_ADMIN` (or `--appimage-extract` when FUSE is disabled in container).

---

## 3. macOS (Tart VM `kiku-lab-clean` or Native `--render` + Isolated Sandbox)

1. **Full fresh-install journey (VM):** Clone `kiku-lab-clean` (`tart clone kiku-lab-clean <tmp-vm>`), run `curl -fsSL <domain> | sh` or DMG verification, test onboarding, permissions, call recording, and auto-update, then delete the clone.
2. **Fast deterministic UI capture (Mac host):** Run the signed/built app binary with `--render <dir>` (which automatically isolates via `Support.sandbox()` and renders every native SwiftUI screen in light & dark mode at exact Retina resolution for side-by-side comparison against Windows & Linux!).
