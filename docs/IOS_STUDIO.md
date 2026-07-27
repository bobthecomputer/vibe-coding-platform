# Neyvia iOS Studio

iOS Studio makes a Windows PC the authoring and compilation machine for a
useful class of iPhone apps. Its default **Windows Native** engine compiles
Neyvia's original clean-room runtime into a real ARM64 Mach-O executable,
packages an Apple `.app`, signs it locally, and emits an `.ipa`. It does not
contact a Mac, start Xcode, or call a hosted build vendor.

The implementation is original Neyvia code, not a fork of another app builder.
It uses LLVM's Mach-O linker and a pinned, separately built signing utility as
toolchain components.

## What “compiled on Windows” means

The default compiler processes are native Windows executables: `clang.exe`,
`ld64.lld.exe`, `llvm-objdump.exe`, and `zsign.exe`. They run directly on the
Windows host. WSL2 is not installed, started, or path-mapped by this engine.
An explicit WSL2 compatibility engine remains available for machines that
already rely on the earlier toolchain.

The current runtime is a small native iOS executable that starts UIKit, creates
a `WKWebView`, and loads the app's bundled Expo/web export. The executable is
native ARM64 iOS code. The product UI is HTML, CSS, and JavaScript inside that
native container. This is deliberately narrower than compiling an arbitrary
SwiftUI or React Native native-module graph.

The Windows Native engine:

1. Uses the project's existing `dist`, `web-build`, or `build/web` export. If
   none exists, it runs a real Expo web export.
2. Compiles `native/ios/neyvia_runtime.c` for `arm64-apple-ios` with Clang.
3. Links a Mach-O executable with `ld64.lld` against clean-room text stubs for
   the public iOS runtime entry points it uses.
4. Generates a binary `Info.plist` and a standard `Payload/AppName.app` bundle.
5. Ad-hoc signs the proof build, or development-signs it with the configured
   private key/P12 and provisioning profile.
6. Packages the signed bundle as an IPA and records compiler, linker, target,
   signature, load-command, artifact hash, and executable hash evidence.

## Apple SDK and Xcode boundary

This lane does not copy or install Xcode, Apple SDK headers, or Apple SDK
libraries on Windows. That avoids pretending Xcode is a Windows application and
avoids making Apple's separately licensed SDK the hidden foundation of the
local compiler.

For full SwiftUI, CocoaPods, Expo native generation, arbitrary React Native
modules, App Store validation, and the Apple simulator, use iOS Studio's
optional private-Mac/Xcode compatibility lane. Apple controls those tools and
their distribution terms.

## Prerequisites

On Windows:

- 64-bit Windows 10/11 and enough free disk space for the LLVM archive and
  extracted tools.
- Node.js when the project needs Neyvia to create an Expo export.
- An existing Expo/React Native project with `expo.ios.bundleIdentifier`, or an
  app created in iOS Studio.

The setup action downloads the pinned official LLVM 22.1.6 Windows archive and
zsign 1.0.8 Windows release, verifies their SHA-256 digests before extraction,
and installs them under `%LOCALAPPDATA%\Neyvia\toolchains\ios-win32`. It does
not require administrator rights or modify the global `PATH`.

## First Windows-native build

1. Start Neyvia with `npm run tauri:dev` and open **iOS Studio**.
2. Select an existing app folder or create a new Expo app.
3. In **Windows Native**, choose **Direct Windows only** to enforce a build with
   no WSL process. **Automatic** also prefers Direct Windows and uses WSL2 only
   when its compatibility toolchain is already available.
4. Select **Install direct compiler**. The action stops on any download, checksum,
   extraction, compiler,
   linker, or signer failure; it does not mark a partial setup as complete.
5. Select **Compile on Windows**.
6. Inspect the completed receipt in
   `.agent_control/windows_ios_builds/<job-id>/receipt.json`.

The output folder also contains `compile.log`, `signing.log`, and
`macho-inspection.txt`. The IPA is only reported as completed after it exists,
its SHA-256 is calculated, and its executable has passed the Mach-O magic check.

## Signing for a registered iPhone

An ad-hoc signature proves the local code-signing pipeline but cannot install
the app on a normal, non-jailbroken iPhone. A device build needs assets from an
Apple Developer account:

- a private key or P12 file;
- its certificate when it is not included in the identity file;
- a provisioning profile containing the app identifier and target device.

Set those paths in **Windows Native**. If the private key or P12 has a password,
provide it only for the current process:

```powershell
$env:NEYVIA_IOS_SIGNING_PASSWORD = "temporary-password"
npm run tauri:dev
```

Neyvia never writes that password to project configuration or build logs. Real
signing assets must not be committed to source control.

## Build modes

### Compile on Windows

Produces a device-architecture ARM64 Mach-O and IPA locally. With no identity,
the result is ad-hoc signed for artifact verification. With a valid identity
and provisioning profile, the result is development signed.

### iOS Simulator (optional Mac)

Produces an unsigned `.app.zip` for Apple's iOS Simulator on a Mac. Apple does
not ship that simulator for Windows.

### Registered iPhone (optional Mac/Xcode)

Produces a development-signed IPA through Xcode. Use this for projects that
depend on arbitrary Apple frameworks, CocoaPods, or native modules outside the
Windows runtime's supported surface.

### TestFlight / App Store (optional Mac/Xcode)

Produces a distribution-signed IPA through Xcode's App Store Connect export
method. Upload and release remain explicit operations.

## Security and proof

Windows compiler settings are stored in `.agent_control/windows_ios.json`.
Only paths and non-secret build settings are stored. Build receipts are stored
under `.agent_control/windows_ios_builds/` and include:

- `host: windows-native`, `engine: win32`, and `nativeProcess: true` for the
  direct engine (or the explicit WSL2 compatibility boundary);
- compiler and Mach-O linker identity;
- ARM64 target and minimum iOS version;
- `LC_CODE_SIGNATURE` inspection result;
- signature kind and signing description;
- exact executable and IPA SHA-256 values;
- compile, signing, and Mach-O inspection paths.

The optional Mac lane keeps its separate source-capsule filtering and SSH proof
model. It excludes secrets, dependency trees, build output, links, and signing
files before transfer.

## CLI operations

After `python -m pip install -e .`:

```powershell
python -m grant_agent.cli ios-studio-create --root C:\projects --name "Pocket Atlas" --directory pocket-atlas --bundle-id com.example.pocketatlas --install-dependencies
python -m grant_agent.cli ios-studio-windows-setup --root C:\projects\pocket-atlas --engine win32
python -m grant_agent.cli ios-studio-windows-save --root C:\projects\pocket-atlas --engine win32 --minimum-ios 16.0
python -m grant_agent.cli ios-studio-status --root C:\projects\pocket-atlas
python -m grant_agent.cli ios-studio-build --root C:\projects\pocket-atlas --mode windows-native
```

Optional development-signing paths:

```powershell
python -m grant_agent.cli ios-studio-windows-save `
  --root C:\projects\pocket-atlas `
  --identity-file C:\signing\development.p12 `
  --provisioning-profile C:\signing\PocketAtlas.mobileprovision
```

Optional Xcode compatibility:

```powershell
python -m grant_agent.cli ios-studio-builder-save --root C:\projects\pocket-atlas --host mac-builder.local --user builder --remote-root "~/NeyviaBuilds"
python -m grant_agent.cli ios-studio-builder-check --root C:\projects\pocket-atlas
python -m grant_agent.cli ios-studio-build --root C:\projects\pocket-atlas --mode app-store
```

## Current limits

- The Windows runtime hosts a web export; it does not yet compile arbitrary
  Swift, SwiftUI, Objective-C frameworks, CocoaPods, or React Native native
  modules.
- Windows cannot run Apple's iOS Simulator. Device testing needs a provisioned
  iPhone, and App Store submission should use the Xcode compatibility lane.
- App capabilities such as push notifications, HealthKit, iCloud, extensions,
  and associated domains require matching entitlements and are not yet exposed
  by Windows Native.
- A completed local receipt proves artifact construction and signature layout,
  not App Review acceptance.

## Troubleshooting

- **Download or checksum fails:** retry on a stable connection. Neyvia does not
  execute or extract a package whose SHA-256 differs from the pinned release.
- **An incomplete toolchain path exists:** preserve it for diagnosis, rename it,
  and rerun setup. Neyvia refuses to overwrite an unexpected partial install.
- **WSL2 compatibility was selected:** verify that WSL2 and a Debian-family
  distribution are installed, then enter that distribution or `default`.
- **Export fails:** install project dependencies and verify `npx expo export
  --platform web` in the project.
- **Development signing fails:** verify the P12/private key, certificate,
  provisioning profile, bundle identifier, registered device, and password.
- **The receipt is failed:** read its `error`, then inspect `compile.log` or
  `signing.log`; failed jobs remain visible instead of being hidden.

References:

- [LLVM 22.1.6 release](https://github.com/llvm/llvm-project/releases/tag/llvmorg-22.1.6)
- [LLVM Mach-O LLD](https://lld.llvm.org/MachO/index.html)
- [zsign 1.0.8](https://github.com/zhlynn/zsign/releases/tag/v1.0.8)
- [Apple Xcode and SDK agreement](https://www.apple.com/legal/sla/docs/xcode.pdf)
- [Apple Developer Program enrollment](https://developer.apple.com/help/account/membership/program-enrollment/)
