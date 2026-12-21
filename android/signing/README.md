# Kirin Bots Android signing key

The CI APKs use a persistent owner-controlled signing key. Generate it once on a trusted computer and keep a private backup. Never regenerate it for routine app updates.

<details>
<summary>1. Generate the keystore</summary>

From the repository root, run this in Windows PowerShell:

~~~powershell
powershell -ExecutionPolicy Bypass -File android/tools/generate-signing-keystore.ps1
~~~

The certificate details are prefilled: Common name Kirin Bots; unit Android; organization Lanzkila; city Kuala Lumpur; state/region Wilayah Persekutuan Kuala Lumpur; country MY. Alias: kirinbots. Key: RSA 2048 / SHA256withRSA. Validity: 10,000 days.

Enter a strong keystore password and confirm it. When keytool asks for the key password, press Enter to reuse the same password. The file is android/signing/kirin-bots-upload.jks.

</details>

<details>
<summary>2. Add the two GitHub Actions secrets</summary>

Run:

~~~powershell
powershell -ExecutionPolicy Bypass -File android/tools/copy-signing-keystore-secret.ps1
~~~

This copies the keystore Base64 value to the clipboard. In the repository, open Settings > Secrets and variables > Actions > New repository secret and add:

| Secret name | Value |
|---|---|
| ANDROID_SIGNING_KEYSTORE_BASE64 | Paste the copied Base64 value |
| ANDROID_SIGNING_PASSWORD | The password used when generating the keystore |

The alias is fixed as kirinbots; no alias secret is needed. The same password is used for the keystore and key.

Both manual APK workflows decode and verify the keystore and sign APKs with it. They fail early if either secret is missing or invalid.

</details>

<details>
<summary>3. Protect the key</summary>

- Keep an encrypted/offline backup of kirin-bots-upload.jks.
- Never commit the JKS file or put it in a public release.
- Do not lose the password. Without both the key file and password, future APKs cannot be signed as compatible updates.
- Never create a replacement keystore for a normal version update.

Android keeps app data, including the locally saved bot token, during an in-place update when the application ID and signing certificate match and the new version code is higher. The existing installation may have been signed by an earlier temporary CI debug key; switching from that certificate to this permanent key can require one uninstall/reinstall. If Android reports a signature conflict during the first switch, preserve the token somewhere safe before reinstalling. Once the permanent-key APK is installed, subsequent updates reuse the same signing identity.

</details>
