// Gateway companion app. v0.3: Jetpack Compose + Material 3 UI (same Compose BOM as UScreen and
// clipsync-lab, so it builds from the local Gradle cache). Everything else stays framework:
// HttpURLConnection, org.json, framework BiometricPrompt + Android Keystore, AlarmManager.
import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.plugin.compose")
}

// 0.5.0: SIGNING (docs/RELEASING.md, "Signing key"). Gradle builds the APK UNSIGNED; the task mcpgwSign<Variant>Apk
// below signs it with apksigner using key rotation (APK Signature Scheme v3 + lineage), so a phone with an app signed
// by the OLD key (0.2 .. 0.4.1, cert 61c2d6f5...2b63fa) accepts it as an update and switches to the NEW 2026 key:
//   v2 block: old key (what Android 9+ checks against the installed app's signer history)
//   v3 block: new key + lineage old -> new (from Android 9; --rotation-min-sdk-version 28, so every supported phone,
//             minSdk 29, uses the new key at once)
// No password is in this repository. The build reads ONE properties file outside it, named by (first found):
//   environment MCPGW_SIGNING_PROPERTIES, or mcpgwSigningProperties in ~/.gradle/gradle.properties
// (Main laptop: ~/.config/mcpgw-android/release-2026.properties, made once by scripts/android-key.py create).
// No file -> the APK build stops with a plain message (the unit tests still run). Never "fix" a signature clash on a
// phone by uninstalling: that wipes pairings and saved passwords; build with the right key instead.
val mcpgwSigningProps: String? = System.getenv("MCPGW_SIGNING_PROPERTIES")?.takeIf { it.isNotBlank() }
    ?: (findProperty("mcpgwSigningProperties") as String?)?.takeIf { it.isNotBlank() }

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
    // 37.1: what Compose 1.13 (Material 3 1.5.0) asks for. targetSdk stays 34, so the app behaves as before.
    compileSdk {
        version = release(37) { minorApiLevel = 1 }
    }

    defaultConfig {
        applicationId = "dev.harshp.mcpgw"
        // 29: the built-in Tailscale library (tsbridge.aar) is built for API 29+.
        minSdk = 29
        targetSdk = 34
        versionCode = appVersion.getValue("code").toInt()   // 0.4.1 was 9; 0.5.0 is 500900
        versionName = appVersion.getValue("name")
    }

    buildTypes {
        // Both unsigned here: mcpgwSign<Variant>Apk signs them (see the top of this file).
        debug {
            signingConfig = null
        }
        release {
            isMinifyEnabled = false
            signingConfig = null
        }
    }

    buildFeatures {
        compose = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    // v0.4: JVM unit tests (app/src/test) for the pure parts: migrations, broker JSON (old and new
    // brokers), update checks. org.json is a real jar there because android.jar only has stubs.
    testOptions {
        unitTests.isReturnDefaultValues = true
        // 0.7.0: the Compose UI tests run on the JVM under Robolectric, which needs the merged manifest and resources.
        unitTests.isIncludeAndroidResources = true
    }
}

dependencies {
    // Compose BOM 2026.12.00 -> material3 1.5.0 (the first stable release with the Material 3 Expressive APIs),
    // Compose 1.13.
    implementation(platform("androidx.compose:compose-bom:2026.12.00"))
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-core")
    implementation("androidx.activity:activity-compose:1.10.1")
    // 0.5.2: the Tailscale sign-in page opens in a Custom Tab (same version as clipsync-lab).
    implementation("androidx.browser:browser:1.8.0")
    // Release notes on the App updates screen: the Markdown parser (BSD-2-Clause, no dependencies of its own) and
    // its GitHub tables. The app draws the result itself (ui/MarkdownText.kt): no WebView, no image loading.
    implementation("org.commonmark:commonmark:0.33.0")
    implementation("org.commonmark:commonmark-ext-gfm-tables:0.33.0")
    // The built-in Tailscale node (tsnet), prebuilt with gomobile, arm64 only. Copied unchanged from
    // clipsync-lab android/app/libs (source: clipsync-lab android/tsbridge, scripts/build_tsbridge.sh).
    // See android/NOTICE.
    implementation(files("libs/tsbridge.aar"))

    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20231013")
    // UI tests without a device. ui-test-manifest (an empty activity to draw into) goes into debug builds only.
    testImplementation("org.robolectric:robolectric:4.14.1")
    testImplementation(platform("androidx.compose:compose-bom:2026.12.00"))
    testImplementation("androidx.compose.ui:ui-test-junit4")
    debugImplementation(platform("androidx.compose:compose-bom:2026.12.00"))
    debugImplementation("androidx.compose.ui:ui-test-manifest")
}

// ------------------------------------------------------------------------------------------------- signing with rotation
// mcpgwSignDebugApk / mcpgwSignReleaseApk: build/outputs/apk/<variant>/app-<variant>-unsigned.apk -> app-<variant>.apk
// (assembleDebug / assembleRelease run them). Passwords go to apksigner only through its environment (env:NAME), never
// on a command line, in a log or in the build output.
fun registerMcpgwSign(variant: String) {
    val cap = variant.replaceFirstChar { it.uppercase() }
    val sign = tasks.register("mcpgwSign${cap}Apk") {
        group = "build"
        description = "Signs the $variant APK with the release key and the rotation lineage (docs/RELEASING.md)."
        dependsOn("package$cap")
        val dir = layout.buildDirectory.dir("outputs/apk/$variant")
        val sdk = androidComponents.sdkComponents.sdkDirectory
        val btVersion = android.buildToolsVersion
        outputs.upToDateWhen { false }
        doLast {
            val propsPath = mcpgwSigningProps ?: throw GradleException(
                "No signing key configured, so no APK can be built. Set the environment variable MCPGW_SIGNING_PROPERTIES " +
                "or add mcpgwSigningProperties=<path> to ~/.gradle/gradle.properties (outside the repo), pointing at the " +
                "release-2026.properties file (Main laptop: ~/.config/mcpgw-android/release-2026.properties). " +
                "See docs/RELEASING.md, \"Signing key\". Unit tests (testDebugUnitTest) need no key.")
            val propsFile = File(propsPath)
            if (!propsFile.isFile) throw GradleException("Signing properties file not found: $propsPath (docs/RELEASING.md, \"Signing key\").")
            val p = Properties()
            propsFile.inputStream().use { stream -> p.load(stream) }
            fun need(k: String): String = (p.getProperty(k) ?: "").trim().takeIf { v -> v.isNotEmpty() }
                ?: throw GradleException("$propsPath has no $k (docs/RELEASING.md, \"Signing key\").")
            fun path(k: String): File = File(need(k)).let { if (it.isAbsolute) it else File(propsFile.parentFile, it.path) }
                .also { if (!it.isFile) throw GradleException("$k file not found: $it") }
            val oldKs = path("oldStoreFile"); val newKs = path("storeFile"); val lineage = path("lineageFile")
            val bt = File(sdk.get().asFile, "build-tools/$btVersion")
            val apksigner = File(bt, "apksigner")
            if (!apksigner.canExecute()) throw GradleException("apksigner not found in $bt")
            val outDir = dir.get().asFile
            val unsigned = File(outDir, "app-$variant-unsigned.apk")
            if (!unsigned.isFile) throw GradleException("expected the unsigned APK at $unsigned")
            val signed = File(outDir, "app-$variant.apk")
            val tmp = File(outDir, "app-$variant.apk.signing")
            tmp.delete()
            fun runSigner(args: List<String>): String {
                val pb = ProcessBuilder(listOf(apksigner.path) + args).redirectErrorStream(true)
                val env = pb.environment()
                env["MCPGW_OLD_STORE_PASS"] = need("oldStorePassword"); env["MCPGW_OLD_KEY_PASS"] = need("oldKeyPassword")
                env["MCPGW_NEW_STORE_PASS"] = need("storePassword"); env["MCPGW_NEW_KEY_PASS"] = need("keyPassword")
                val proc = pb.start()
                val out = proc.inputStream.bufferedReader().readText()
                if (proc.waitFor() != 0) {
                    tmp.delete()
                    throw GradleException("apksigner failed: " + out.lines().filter { it.isNotBlank() && !it.startsWith("WARNING:") }.takeLast(3).joinToString(" / "))
                }
                return out
            }
            runSigner(listOf("sign", "--in", unsigned.path, "--out", tmp.path,
                "--v1-signing-enabled", "false", "--v2-signing-enabled", "true", "--v3-signing-enabled", "true",
                "--v4-signing-enabled", "false", "--rotation-min-sdk-version", "28",
                "--ks", oldKs.path, "--ks-key-alias", need("oldKeyAlias"),
                "--ks-pass", "env:MCPGW_OLD_STORE_PASS", "--key-pass", "env:MCPGW_OLD_KEY_PASS",
                "--next-signer",
                "--ks", newKs.path, "--ks-key-alias", need("keyAlias"),
                "--ks-pass", "env:MCPGW_NEW_STORE_PASS", "--key-pass", "env:MCPGW_NEW_KEY_PASS",
                "--lineage", lineage.path))
            val v = runSigner(listOf("verify", "-v", "--min-sdk-version", "29", tmp.path))
            if (!Regex("(?m)^Verified using v3 scheme \\(APK Signature Scheme v3\\): true").containsMatchIn(v))
                throw GradleException("the signed APK has no valid v3 signature")
            if (!tmp.renameTo(signed)) throw GradleException("cannot write $signed")
            logger.lifecycle("signed $signed (v2 old key, v3 new key + lineage)")
        }
    }
    tasks.matching { it.name == "assemble$cap" }.configureEach { dependsOn(sign) }
}
registerMcpgwSign("debug")
registerMcpgwSign("release")
