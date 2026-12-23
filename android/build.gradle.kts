// Top-level build: plugin versions. Same AGP/Kotlin/Compose plugin as uscreen-pro (UScreen) so the build works from the cache.
plugins {
    id("com.android.application") version "8.9.3" apply false
    id("org.jetbrains.kotlin.android") version "2.1.20" apply false
    id("org.jetbrains.kotlin.plugin.compose") version "2.1.20" apply false
}
