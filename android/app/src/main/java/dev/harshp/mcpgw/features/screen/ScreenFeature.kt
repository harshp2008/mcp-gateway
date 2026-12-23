package dev.harshp.mcpgw.features.screen

/**
 * PLANNED, not built: view a paired computer's screen from the phone over Tailscale.
 * Idea: the broker (or a sibling service) exposes a low-rate frame stream; this package gets
 * its own Activity and uses core.GatewayClient for auth. Keep it light for the Android TV box.
 */
internal object ScreenFeature
