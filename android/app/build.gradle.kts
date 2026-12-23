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

// 0.5.0: ONE version for the gateway and the app. The VERSION file at the top of the repo is the only place it is
// written; gateway/appversion.py turns it (plus git: tag, commits since it, uncommitted changes) into the
// versionName and a versionCode that only goes up (docs/UPDATES.md, "Version numbers"):
//   release (HEAD == tag vX.Y.Z, clean)  name X.Y.Z                      code major*10M + minor*100k + patch*1k + 900
//   dev (anything else)                  name X.Y.Z-dev.N+sha[.dirty]    code ... + N (1..199)
val appVersion: Map<String, String> = run {
    val script = rootDir.resolve("../gateway/appversion.py")
    val out = try {
        providers.exec {
            commandLine("python3", "-I", script.path, "--repo", rootDir.resolve("..").canonicalPath, "--gradle")
        }.standardOutput.asText.get()
    } catch (e: Exception) {
        throw GradleException("Cannot read the app version: `python3 -I gateway/appversion.py --gradle` failed (${e.message}). " +
            "It needs python3 and git, and a VERSION file like 0.5.0.")
    }
    val kv = out.lines().filter { "=" in it }.map { it.substringBefore("=") to it.substringAfter("=") }
    kv.filter { it.first == "warning" }.forEach { logger.warn("WARNING (app version): ${it.second}") }
    kv.toMap()
}
if (appVersion["dirty"] == "true") {
    // stderr, not logger.warn: shown even with `gradlew -q`.
    System.err.println(
        "\n##########################################################################################\n" +
        "##  DIRTY BUILD: uncommitted changes. versionName ${appVersion["name"]}.\n" +
        "##  Fine for testing on your own phone; NEVER publish it (release.sh refuses it).\n" +
        "##########################################################################################"
    )
}

android {
    namespace = "dev.harshp.mcpgw"
    compileSdk = 36

    defaultConfig {
        applicationId = "dev.harshp.mcpgw"
        // 29: the built-in Tailscale library (tsbridge.aar) is built for API 29+.
        minSdk = 29
        targetSdk = 34
        versionCode = appVersion.getValue("code").toInt()   // 0.4.1 was 9; 0.5.0 is 500900
        versionName = appVersion.getValue("name")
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
