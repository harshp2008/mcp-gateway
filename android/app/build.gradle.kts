// Gateway companion app. No AndroidX libraries on purpose: plain framework Activity/Service,
// HttpURLConnection and org.json, so the app is small and builds offline.
plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "dev.harshp.mcpgw"
    compileSdk = 36

    defaultConfig {
        applicationId = "dev.harshp.mcpgw"
        // 29: the built-in Tailscale library (tsbridge.aar) is built for API 29+.
        minSdk = 29
        targetSdk = 34
        versionCode = 5
        versionName = "0.2.3"
    }

    buildTypes {
        release {
            isMinifyEnabled = false
        }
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
    // Kotlin stdlib comes from the Kotlin plugin.
    // The built-in Tailscale node (tsnet), prebuilt with gomobile, arm64 only. Copied unchanged from
    // clipsync-lab android/app/libs (source: clipsync-lab android/tsbridge, scripts/build_tsbridge.sh).
    // See android/NOTICE.
    implementation(files("libs/tsbridge.aar"))
}
