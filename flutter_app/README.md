# InstaKeep Flutter app

This Android app uses the existing Python backend in the project root; it does not embed the downloader. The mobile library is separate from the website's browser library. Files in the app library expire after 10 days; use Share to save a separate copy outside the app. Uninstalling the app removes its library.

## Connect to the backend

The default address `http://10.0.2.2:8000` reaches the development computer from an Android emulator. For a physical phone, run the backend on a reachable network interface and set the computer's LAN address in the app using the settings button. For example, run this command from the project root:

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

With both devices on the same network and the firewall permitting access, enter an address such as `http://192.168.1.10:8000` in the app. Use your computer's actual local IP. The debug APK allows local HTTP; a release build requires an HTTPS backend. `localhost` on a phone refers to the phone itself. Use a server you control and configure its signing key as described in the root README. Instagram availability and the backend's session requirements still apply.

## Build

Flutter, Java and the Android SDK were downloaded into `flutter_sdk` and `tooling` in the project root. Windows tools may require a short path because the project is nested inside OneDrive; an `X:` mapping to this folder was used during setup. Set Flutter's SDK and JDK configuration for your environment, then from this directory run:

```powershell
flutter pub get
flutter analyze
flutter test
flutter build apk --debug
```

The debug APK is written to `build/app/outputs/flutter-apk/app-debug.apk`. It is for testing; a Play Store release needs a unique application ID, a signing key, a production HTTPS backend, and release testing. The Android project is included; iOS project generation and an iOS build require separate setup on a Mac with Xcode.
