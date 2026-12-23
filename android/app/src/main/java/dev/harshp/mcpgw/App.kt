package dev.harshp.mcpgw

import android.app.Application
import dev.harshp.mcpgw.core.EmbeddedTailnet
import dev.harshp.mcpgw.core.Notifications

class App : Application() {
    override fun onCreate() {
        super.onCreate()
        Notifications.createChannels(this)
        // The built-in Tailscale node starts with the process: app open, watcher service, boot.
        EmbeddedTailnet.init(this)
    }
}
