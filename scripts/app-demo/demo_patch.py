"""Turn a checkout of the Gateway app into a screenshot DEMO build (never shipped, never on Harsh's phone).

usage: python3 -I demo_patch.py ANDROID_DIR APP_ID LABEL

- its own application id (installs beside the real app, own data), its own label;
- GatewayClient also accepts loopback (the throwaway brokers reach the tablet through `adb reverse`);
- built-in Tailscale off by default (no tailnet node, no sign-in);
- no FLAG_SECURE (screencap sees dialogs and the approval screen);
- ApprovalActivity exported (opened by `am start` with a request's extras);
- theme, font scale, setup state and onboarding step come from shared_prefs/demo.xml, written with run-as:
  dark (bool), font (float, set through the Configuration so Android's own non-linear scaling applies),
  setup_ok (bool), step (int), route (string: onboarding | add).
"""
import re
import sys

root, app_id, label = sys.argv[1], sys.argv[2], sys.argv[3]
J = root + "/app/src/main/java/dev/harshp/mcpgw/"


def patch(path, old, new, count=1):
    s = open(path).read()
    if old not in s:
        sys.exit(f"demo_patch: not found in {path}: {old[:60]!r}")
    s = s.replace(old, new, count)
    open(path, "w").write(s)


patch(root + "/app/build.gradle.kts", 'applicationId = "dev.harshp.mcpgw"', f'applicationId = "{app_id}"')
patch(root + "/app/src/main/res/values/strings.xml", '<string name="app_name">Gateway</string>',
      f'<string name="app_name">{label}</string>')
patch(root + "/app/src/main/AndroidManifest.xml",
      'android:name=".features.sudo.ApprovalActivity"\n            android:excludeFromRecents="true"\n            android:exported="false"',
      'android:name=".features.sudo.ApprovalActivity"\n            android:excludeFromRecents="true"\n            android:exported="true"')
patch(J + "core/GatewayClient.kt", "4 -> u(0) == 100 && (u(1) and 0xc0) == 64",
      "4 -> a.isLoopbackAddress || (u(0) == 100 && (u(1) and 0xc0) == 64)")
patch(J + "core/EmbeddedTailnet.kt", 'get() = prefs().getBoolean("enabled", true)', 'get() = prefs().getBoolean("enabled", false)')
patch(J + "ui/Components.kt", "properties = DialogProperties(securePolicy = SecureFlagPolicy.SecureOn),",
      "properties = DialogProperties(securePolicy = SecureFlagPolicy.Inherit),")
patch(J + "features/sudo/ComputerScreen.kt", "DialogProperties(securePolicy = SecureFlagPolicy.SecureOn, dismissOnClickOutside = false)",
      "DialogProperties(securePolicy = SecureFlagPolicy.Inherit, dismissOnClickOutside = false)")
patch(J + "features/sudo/ApprovalActivity.kt",
      "window.setFlags(WindowManager.LayoutParams.FLAG_SECURE, WindowManager.LayoutParams.FLAG_SECURE)",
      "// demo: no FLAG_SECURE")

# setup state from the demo prefs
s = open(J + "ui/HomeScreen.kt").read()
s = re.sub(r"fun notificationsAllowed\(ctx: Context\) = \(Build\.VERSION\.SDK_INT < 33 \|\|\n.*\n.*areNotificationsEnabled\(\) != false\n",
           'fun notificationsAllowed(ctx: Context) = ctx.getSharedPreferences("demo", Context.MODE_PRIVATE).getBoolean("setup_ok", true)\n', s)
s = re.sub(r"fun batteryExempt\(ctx: Context\) =\n.*isIgnoringBatteryOptimizations\(ctx\.packageName\) == true\n",
           'fun batteryExempt(ctx: Context) = ctx.getSharedPreferences("demo", Context.MODE_PRIVATE).getBoolean("setup_ok", true)\n', s)
if 'getBoolean("setup_ok", true)' not in s or s.count('getBoolean("setup_ok", true)') != 2:
    sys.exit("demo_patch: setup checks not replaced")
open(J + "ui/HomeScreen.kt", "w").write(s)

# onboarding step
patch(J + "ui/OnboardingScreen.kt", "var step by rememberSaveable { mutableIntStateOf(0) }",
      'val demoCtx = LocalContext.current\n    var step by rememberSaveable { mutableIntStateOf(demoCtx.getSharedPreferences("demo", android.content.Context.MODE_PRIVATE).getInt("step", 0)) }')

# theme + font scale through the Configuration (both activities)
DEMO_CTX = '''
    override fun attachBaseContext(newBase: android.content.Context) {
        val d = newBase.getSharedPreferences("demo", android.content.Context.MODE_PRIVATE)
        val c = android.content.res.Configuration(newBase.resources.configuration)
        c.fontScale = d.getFloat("font", 1f)
        val night = if (d.getBoolean("dark", true)) android.content.res.Configuration.UI_MODE_NIGHT_YES else android.content.res.Configuration.UI_MODE_NIGHT_NO
        c.uiMode = (c.uiMode and android.content.res.Configuration.UI_MODE_NIGHT_MASK.inv()) or night
        super.attachBaseContext(newBase.createConfigurationContext(c))
    }
'''
patch(J + "ui/MainActivity.kt", "class MainActivity : ComponentActivity() {\n", "class MainActivity : ComponentActivity() {\n" + DEMO_CTX)
patch(J + "features/sudo/ApprovalActivity.kt", "class ApprovalActivity : ComponentActivity() {\n",
      "class ApprovalActivity : ComponentActivity() {\n" + DEMO_CTX)
# demo routes
patch(J + "ui/MainActivity.kt", "        if (i?.hasExtra(SignInReturn.EXTRA_RETURN) == true)",
      '        when (i?.getStringExtra("demo_route")) { "onboarding" -> { nav.push(Route.Onboarding); return }; "add" -> { nav.push(Route.Add()); return } }\n'
      "        if (i?.hasExtra(SignInReturn.EXTRA_RETURN) == true)")
print("demo_patch: ok", app_id)
