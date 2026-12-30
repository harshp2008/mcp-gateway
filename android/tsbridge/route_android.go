package tsbridge

import "tailscale.com/net/netmon"

// setDefaultRoute tells Tailscale which interface is the default one, which it cannot find by itself on Android.
func setDefaultRoute(ifName string) { netmon.UpdateLastKnownDefaultRouteInterface(ifName) }
