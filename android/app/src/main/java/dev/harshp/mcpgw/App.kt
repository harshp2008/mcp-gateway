package dev.harshp.mcpgw

import android.app.Application
import dev.harshp.mcpgw.core.EmbeddedTailnet
import dev.harshp.mcpgw.core.Notifications
import dev.harshp.mcpgw.features.sudo.PendingStore
import dev.harshp.mcpgw.ui.Live

class App : Application() {
    override fun onCreate() {
        super.onCreate()
        // Before anything reads saved data (pairings, passwords).
        dev.harshp.mcpgw.core.Migrations.run(this)
        Notifications.createChannels(this)
        // The built-in Tailscale node starts with the process: app open, watcher service, boot.
        EmbeddedTailnet.init(this)
        // Screens redraw when the watcher or the Tailscale node changes something.
        PendingStore.addListener { Live.bump() }
        EmbeddedTailnet.addListener { Live.bump() }
        // v0.4: daily update check (keeps an existing schedule; off in App updates).
        dev.harshp.mcpgw.core.Updater.schedule(this)
    }
}
