# Kirin Bots Android signing setup

## Create the permanent signing key

From Windows Explorer, double-click:

`generate-signing-keystore.cmd`

Or run that file from PowerShell or Command Prompt. It locates `keytool` from `JAVA_HOME`, the system PATH, or the usual Android Studio JBR installation folders. The certificate identity and alias are already filled in; only the keystore password is requested by Java.

When keytool asks for the key password, press Enter to reuse the keystore password.

The output is:

`android/signing/kirin-bots-upload.jks`

The entire `android/signing/` directory is excluded by Git. Back up the JKS privately and do not delete or regenerate it after the first signed APK is distributed.

## Copy the Base64 value for GitHub Actions

After generating the key, double-click:

`copy-signing-keystore-secret.cmd`

The script creates this local text file:

`android/signing/kirin-bots-upload.base64.txt`

It also attempts to copy the same value to the clipboard. If clipboard access fails, open the text file, press Ctrl+A, then Ctrl+C. Both the JKS and Base64 text file are inside the Git-ignored `android/signing/` directory.

Add the value under Repository Settings → Secrets and variables → Actions as:

- `ANDROID_SIGNING_KEYSTORE_BASE64`: contents of the Base64 text file
- `ANDROID_SIGNING_PASSWORD`: the password chosen when generating the keystore

The key alias is fixed to `kirinbots`; no extra secret is needed.

Never commit the JKS file or Base64 text file, and never put the keystore password in the repository, chat, issue tracker, or workflow logs.
