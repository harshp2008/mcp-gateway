package dev.harshp.mcpgw

import android.app.Application
import dev.harshp.mcpgw.core.Notifications

class App : Application() {
    override fun onCreate() {
        super.onCreate()
        Notifications.createChannels(this)
    }
}
