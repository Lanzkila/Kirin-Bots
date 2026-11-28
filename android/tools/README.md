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

It copies the Base64 representation to the Windows clipboard. Add it under Repository Settings → Secrets and variables → Actions as:

- `ANDROID_SIGNING_KEYSTORE_BASE64`: clipboard contents
- `ANDROID_SIGNING_PASSWORD`: the password chosen when generating the keystore

The key alias is fixed to `kirinbots`; no extra secret is needed.

Never commit the JKS file or put the keystore password in the repository, chat, issue tracker, or workflow logs.
