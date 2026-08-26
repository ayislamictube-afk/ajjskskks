# OmniHost Pro — Android wrapper

Wraps your existing `app.py` (unchanged) inside a native Android app:

- `app/src/main/python/app.py` — **your file, byte-for-byte, untouched.**
- `app/src/main/python/launcher.py` — 3-line helper that runs `app.py` the
  same way `python app.py` would (see comment inside the file for why).
- `FlaskForegroundService.kt` — starts the embedded Python runtime
  (via [Chaquopy](https://chaquo.com/chaquopy/)) on a background thread,
  holds a wake lock, and shows the persistent notification Android requires
  for foreground services.
- `MainActivity.kt` — starts that service, polls `127.0.0.1:5000` until the
  Flask server answers, then loads it in a full-screen `WebView`.

This uses **Chaquopy** rather than Kivy/BeeWare, because Chaquopy embeds a
real CPython interpreter inside a normal Android Studio project and gives
you a native `WebView` for free — it's the most reliable of the three
approaches for "run my existing Flask app + show it in a WebView."

## Project structure

```
OmniHostApp/
├── build.gradle                 (project root)
├── settings.gradle
├── gradle.properties
└── app/
    ├── build.gradle              (Chaquopy + pip deps configured here)
    ├── proguard-rules.pro
    └── src/main/
        ├── AndroidManifest.xml
        ├── python/
        │   ├── app.py             ← your file, unmodified
        │   └── launcher.py
        ├── java/com/omnihost/app/
        │   ├── MainActivity.kt
        │   └── FlaskForegroundService.kt
        └── res/
            ├── layout/activity_main.xml
            ├── values/strings.xml
            ├── values/themes.xml
            └── drawable/ic_launcher.xml
```

## Prerequisites

1. **Android Studio** (Hedgehog/2023.1 or newer) with:
   - Android SDK Platform 34
   - NDK — Chaquopy will prompt to install the exact version it needs the
     first time you sync.
2. Free disk space: Chaquopy downloads a prebuilt Python distribution for
   each ABI the first time you build (a few hundred MB).

## Step-by-step build

1. Open Android Studio → **Open** → select the `OmniHostApp` folder.
   Android Studio will generate the missing Gradle wrapper files
   (`gradlew`, `gradlew.bat`, `gradle/wrapper/gradle-wrapper.jar`)
   automatically on first sync — that binary jar can't be shipped in a
   plain zip, which is why it's not in this project yet.
   - If you'd rather do it from the command line, run once (with Gradle
     installed): `gradle wrapper --gradle-version 8.6`
2. Let Gradle Sync finish. On first sync it will ask to install the NDK
   version Chaquopy needs — accept that prompt.
3. Build the APK:
   - In Android Studio: **Build → Build Bundle(s) / APK(s) → Build APK(s)**
   - Or from a terminal in the project root:
     ```
     ./gradlew assembleDebug
     ```
     The APK will be at:
     `app/build/outputs/apk/debug/app-debug.apk`
4. Install on a device (USB debugging enabled) or emulator:
   ```
   ./gradlew installDebug
   ```
   or drag the APK onto an emulator / `adb install app-debug.apk`.
5. Open the app. On first launch it will ask for the notification
   permission (Android 13+) — needed for the persistent "server running"
   notification, then it starts the foreground service and loads the
   dashboard automatically once Flask is listening on port 5000.

## Notes / things worth knowing

- **Persistence**: `START_STICKY` + a partial wake lock + a foreground
  service is exactly what requirement #4/#5 asked for. Android *will* still
  stop the app if the user force-stops it from Settings or swipes it away
  on some aggressive OEM battery managers (Xiaomi/MIUI, some Samsung
  builds) — that's an OS-level battery-optimization restriction that no
  app can fully override, only reduce by asking the user to disable
  battery optimization for the app.
- **`psutil`** is intentionally *not* installed via pip in `build.gradle`.
  It's a C-extension package and Chaquopy's precompiled-wheel support for
  it is inconsistent across Android ABIs/API levels; your `app.py` already
  handles its absence gracefully (`PSUTIL_AVAILABLE = False`), so the
  system-stats endpoint will just report reduced metrics instead of
  failing to build. If you want it, add `install "psutil"` to the `pip {}`
  block in `app/build.gradle` and rebuild — if Chaquopy can't find a wheel
  for your `abiFilters`/`minSdk`, the build will simply fail and you can
  remove it again.
- **`yt-dlp`** is installed, so the video-downloader tab works as-is.
- **ABI**: `abiFilters "arm64-v8a"` in `app/build.gradle` targets modern
  64-bit phones only, to keep the first build fast. Add
  `"armeabi-v7a", "x86_64"` to that list for older devices/emulators —
  each ABI roughly adds to build time and APK size.
- **App name / icon**: `strings.xml` sets the name to "OmniHost Pro" and
  a simple vector icon is included (`drawable/ic_launcher.xml`) so the
  project builds without needing external image assets. Swap it via
  **Image Asset Studio** in Android Studio (right-click `res` → New →
  Image Asset) any time.

## Why I can't hand you a pre-built, guaranteed-error-free APK

Building an Android APK needs the Android SDK/NDK and Chaquopy's Python
distribution, both fetched from Google's and Chaquopy's servers, and a
full Gradle build (5–15 minutes on first run). I don't have an Android
build environment or network access in this chat to actually run that
build and hand you a tested binary — so what's in this zip is the
complete, hand-written source for the project described above, not a
compiled APK. Following the steps above in Android Studio will produce the
APK. If Gradle reports an error during your build, paste it back to me
and I'll fix the specific file it points to.
