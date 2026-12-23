// Gateway companion app. v0.3: Jetpack Compose + Material 3 UI (same Compose BOM as UScreen and
// clipsync-lab, so it builds from the local Gradle cache). Everything else stays framework:
// HttpURLConnection, org.json, framework BiometricPrompt + Android Keystore, AlarmManager.
plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

// v0.3.1: one signing key for every build, on either laptop, so `adb install -r` always works and
// an update never wipes saved passwords or pairings. The key is a copy of the debug key the 0.2/0.3
// installs were signed with (cert SHA-256 61c2d6f5...2b63fa), kept OUTSIDE the repo at
// ~/.config/mcpgw-android/signing.keystore (backup: ~/mcp-gateway-backups/mcpgw-android-signing.keystore).
// Missing file -> falls back to the default debug key with a warning (that APK may not install over
// the existing app; never uninstall to "fix" it, copy the keystore instead).
val mcpgwKeystore = file(System.getProperty("user.home") + "/.config/mcpgw-android/signing.keystore")
if (!mcpgwKeystore.exists()) {
    logger.warn("WARNING: ${mcpgwKeystore} not found; signing with the default debug key. " +
        "Copy the keystore from ~/mcp-gateway-backups/mcpgw-android-signing.keystore or this APK won't update the installed app.")
}

android {
    namespace = "dev.harshp.mcpgw"
    compileSdk = 36

    defaultConfig {
        applicationId = "dev.harshp.mcpgw"
        // 29: the built-in Tailscale library (tsbridge.aar) is built for API 29+.
        minSdk = 29
        targetSdk = 34
        versionCode = 8
        versionName = "0.4.0"
    }

    signingConfigs {
        create("mcpgw") {
            storeFile = mcpgwKeystore
            storePassword = "android"
            keyAlias = "androiddebugkey"
            keyPassword = "android"
        }
    }

    buildTypes {
        debug {
            if (mcpgwKeystore.exists()) signingConfig = signingConfigs.getByName("mcpgw")
        }
        release {
            isMinifyEnabled = false
            if (mcpgwKeystore.exists()) signingConfig = signingConfigs.getByName("mcpgw")
        }
    }

    buildFeatures {
        compose = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }

    // v0.4: JVM unit tests (app/src/test) for the pure parts: migrations, broker JSON (old and new
    // brokers), update checks. org.json is a real jar there because android.jar only has stubs.
    testOptions {
        unitTests.isReturnDefaultValues = true
    }
}

dependencies {
    // Compose BOM 2025.09.00 -> material3 1.3.2 (latest stable line the BOM maps; AGP 8.9.3 / Kotlin 2.1.20).
    implementation(platform("androidx.compose:compose-bom:2025.09.00"))
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-core")
    implementation("androidx.activity:activity-compose:1.10.1")
    // The built-in Tailscale node (tsnet), prebuilt with gomobile, arm64 only. Copied unchanged from
    // clipsync-lab android/app/libs (source: clipsync-lab android/tsbridge, scripts/build_tsbridge.sh).
    // See android/NOTICE.
    implementation(files("libs/tsbridge.aar"))

    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20231013")
}
