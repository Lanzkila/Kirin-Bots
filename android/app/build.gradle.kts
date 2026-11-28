plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.plugin.compose")
    id("com.chaquo.python")
}
val versionSource = rootProject.file("buildsrc/version.kt").readText()
val appVersionName = Regex("""VERSION_NAME\s*=\s*"([^"]+)""")
    .find(versionSource)?.groupValues?.get(1)
    ?: error("VERSION_NAME missing from buildsrc/version.kt")
val persistentSigningPassword = providers.environmentVariable("ANDROID_SIGNING_PASSWORD").orNull
val persistentSigningAlias = providers.environmentVariable("ANDROID_SIGNING_KEY_ALIAS").orNull ?: "kirinbots"
val persistentSigningPath = providers.environmentVariable("ANDROID_SIGNING_KEYSTORE_PATH").orNull
val persistentSigningFile = persistentSigningPath?.let { rootProject.file(it) }
val persistentSigningEnabled = persistentSigningFile?.isFile == true &&
    !persistentSigningPassword.isNullOrBlank()

val appVersionCode = Regex("""VERSION_CODE\s*=\s*(\d+)""")
    .find(versionSource)?.groupValues?.get(1)?.toInt()
    ?: error("VERSION_CODE missing from buildsrc/version.kt")

android {
    namespace = "com.lanzkila.kirinbots"
    compileSdk {
        version = release(37) {
            minorApiLevel = 0
        }
    }
    ndkVersion = "27.2.12479018"
    defaultConfig {
        applicationId = "com.lanzkila.kirinbots"
        minSdk = 26
        targetSdk = 36
        versionCode = appVersionCode
        versionName = appVersionName
        ndk {
            // Chaquopy 3.13 supports these 64-bit Android ABIs.
            abiFilters += listOf("arm64-v8a", "x86_64")
        }
    }

    // Use the owner-controlled key for CI debug APKs whenever it is configured.
    // Local builds without CI secrets continue to use Android's normal debug key.
    signingConfigs {
        if (persistentSigningEnabled) {
            create("persistent") {
                storeFile = requireNotNull(persistentSigningFile)
                storePassword = requireNotNull(persistentSigningPassword)
                keyAlias = persistentSigningAlias
                keyPassword = requireNotNull(persistentSigningPassword)
                storeType = "JKS"
            }
        }
    }
    buildTypes {
        getByName("debug") {
            if (persistentSigningEnabled) {
                signingConfig = signingConfigs.getByName("persistent")
            }
        }
    }

    // Produce one APK per supported ABI plus a combined universal APK.
    splits {
        abi {
            isEnable = true
            reset()
            include("arm64-v8a", "x86_64")
            isUniversalApk = true
        }
    }

    // Koe brings Netty JARs that repeat this build-only index resource.
    // It is not needed by the Android runtime and must be excluded when merging.
    packaging {
        jniLibs {
            // Koe's Lava NativeLibraryLoader opens the installed .so by absolute path.
            useLegacyPackaging = true
        }
        resources {
            excludes += listOf(
                "META-INF/INDEX.LIST",
                "META-INF/io.netty.versions.properties"
            )
        }
    }

    buildFeatures { compose = true }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

chaquopy {
    defaultConfig {
        version = "3.13"
        buildPython("python3.13")
        pip {
            install("yt-dlp==2026.10.26")
        }
    }
}

// Koe's DAVE JNI binding needs a small native library built for the Android ABIs.
val daveJniOutputDirectory = layout.buildDirectory.dir("generated/dave-jniLibs").get().asFile
android.sourceSets.getByName("main").jniLibs.srcDir(daveJniOutputDirectory)

val buildDaveAndroidNatives = tasks.register<Exec>("buildDaveAndroidNatives") {
    group = "build"
    description = "Build Discord DAVE JNI libraries for arm64-v8a and x86_64."
    val buildScript = rootProject.file("tools/build-dave-android.sh")
    inputs.file(buildScript)
    inputs.property("libdaveVersion", "0.2.0")
    outputs.dir(daveJniOutputDirectory)
    doFirst {
        commandLine("bash", buildScript.absolutePath, daveJniOutputDirectory.absolutePath)
    }
}

// APK packaging must not proceed without matching DAVE native libraries.
tasks.configureEach {
    if (name.startsWith("merge") && name.endsWith("JniLibFolders")) {
        dependsOn(buildDaveAndroidNatives)
    }
}

dependencies {
    implementation("androidx.activity:activity-compose:1.13.0")
    implementation(platform("androidx.compose:compose-bom:2026.09.00"))
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.animation:animation")
    implementation("androidx.compose.material:material-icons-extended")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.10.2")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("dev.kord:kord-core:0.19.0-SNAPSHOT")
    implementation("dev.kord:kord-core-voice:0.19.0-SNAPSHOT")
    // Koe replaces Kord Voice transport and implements current Discord Voice/DAVE.
    implementation("moe.kyokobot.koe:core:3.1.0")
    implementation("moe.kyokobot.libdave:impl-jni:0.2.0")
    implementation("dev.ffmpegkit-maintained:ffmpeg-kit-full:8.1.9")
    debugImplementation("androidx.compose.ui:ui-tooling")
    testImplementation("junit:junit:4.13.2")
}
