// Gateway companion app. v0.3: Jetpack Compose + Material 3 UI (same Compose BOM as UScreen and
// clipsync-lab, so it builds from the local Gradle cache). Everything else stays framework:
// HttpURLConnection, org.json, framework BiometricPrompt + Android Keystore, AlarmManager.
plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

android {
    namespace = "dev.harshp.mcpgw"
    compileSdk = 36

    defaultConfig {
        applicationId = "dev.harshp.mcpgw"
        // 29: the built-in Tailscale library (tsbridge.aar) is built for API 29+.
        minSdk = 29
        targetSdk = 34
        versionCode = 6
        versionName = "0.3.0"
    }

    buildTypes {
        release {
            isMinifyEnabled = false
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
}
