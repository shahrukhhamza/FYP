# CamGuard Android app

A small native app (Android 7 and newer) that opens the CamGuard server's own pages, so administrators, operators and guards see the same screens and use the same accounts. It adds what a website cannot do:

- A guard's phone rings like an alarm when an alert is sent to them, with the app closed or the phone locked, until someone answers. **I'm on my way** works from the lock screen.
- Administrators and operators get a notification for each new alert.
- It warns when the phone has no connection to the server or is signed out.

The server address is typed once and can be changed (Back, then **Change server**). Laptop on the same Wi-Fi: type its IP, or press **Find it on this Wi-Fi**. Hosted server: type its address.

How it works: while someone is signed in, `AlertService` asks the server for new alerts every 4 seconds (8 for administrators and operators). There is no Google or Firebase account to set up, but the phone needs a connection to the server.

## Updates without touching the phones
- **Features, pages and AI models** live on the server. The hosted server takes every push to `main` by itself (`deploy/setup-server.sh`), and the app always shows the server's current pages.
- **The server address** is in `release/app.json`. Every app reads it at start and follows it, unless the person typed their own address.
- **The app itself:** publish the new APK, then raise `version` in `release/app.json`. Every app then offers the download. Android always asks the person to confirm the install.

## Build and test
- Android Studio: open the `android` folder. Command line: `gradle -p android :app:assembleRelease` (JDK 17).
- `.github/workflows/android.yml` builds it on every change and runs `test/drive.py` with `release/CamGuard.apk` on Android 11 and 15 emulators against the real server.
- Raise `versionCode` in `app/build.gradle` for each new version, and sign every version with the same key. Android refuses an update signed with another key. Put the signed file in `release/CamGuard.apk`. **Never commit the key or its password.**
