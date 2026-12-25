# Design review mockups (2026-12-25)

These are images for discussion, not app code. Each pair shows 0.7.1 as it is (left, from the
[M3 audit's screenshots](../0.7.1-audit/README.md)) beside a mockup (right). The mockups are composables that use the
app's own `GatewayTheme`, rendered by Robolectric at a phone's size (384 dp, 450 dpi) in a throwaway clone of
`v0.7.1`. The record they belong to is [2026-12-25_1110_design-review.md](../../experiments/2026-12-25_1110_design-review.md).

| File | Problem | Option |
| --- | --- | --- |
| [home-dark.png](home-dark.png), [home-light.png](home-light.png) | P1 bypass as an alarm, P4 offline hidden | 1A: calm tonal "not asking" row with Turn off; offline in the Approvals card |
| [home-amber-dark.png](home-amber-dark.png), [home-amber-light.png](home-amber-light.png) | P1 | 1B: the same in an amber add-on colour |
| [approval-dark.png](approval-dark.png) | P2 one-tap trust | 2A: buttons fixed at the bottom, trust named on the button |
| [computer-dark.png](computer-dark.png), [computer-light.png](computer-light.png) | P3 no type step, long help | 3A: title 16 over text 14, one line of help, one row of connected choices |
| [connected-group-fit.png](connected-group-fit.png) | P9 | How many connected choices fit at 384 dp: six and five clip "No limit", four fit |
| [history-dark.png](history-dark.png) | P6 History's wording | 6A: setting changes as sentences, commands in mono, by day |

Sources: [MockupsTest.kt.txt](MockupsTest.kt.txt) (the composables; to render it again, copy it to
`android/app/src/test/java/dev/harshp/mcpgw/MockupsTest.kt` in a throwaway clone and run
`./gradlew --offline :app:testDebugUnitTest --tests 'dev.harshp.mcpgw.MockupsTest' -PmcpgwSigningProperties=` with
JDK 21; it writes to `app/build/outputs/mockups/`) and [pairs.py.txt](pairs.py.txt) (makes the labelled pairs).
Running the render takes about 2.5 GB of RAM. Don't start it while other heavy runs are going: see the record's
incident note.
