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
        minSdk = 26
        targetSdk = 34
        versionCode = 1
        versionName = "0.1.0"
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
    // Kotlin stdlib comes from the Kotlin plugin. Nothing else.
}
