# Morning checklist: verify the multi-device facts on real apps

Everything below was built and tested with local stand-ins only. These steps check it with your real apps and a
second computer. Each step says what to run and what to look for. Nothing here changes your trust list.

1. **Does claude.ai keep one session id per chat?** On the gateway computer: `mcp-gateway debug trace on`.
   In claude.ai open chat A, ask "call gateway_status" twice. Open chat B, ask the same once. Then
   `mcp-gateway debug trace show`. Good: two different session ids, each used for all calls of its chat.
   Bad: one id for both chats (then rely on the popup + footer). Finish with `mcp-gateway debug trace off`.

2. **Which apps send headers / accept the same server twice?** With the trace still on (and, from 0.1.5, a connect
   window open: `mcp-gateway connect open`), connect once from each
   app you use (claude.ai, Claude Desktop, Claude Code, Gemini). In each "add custom connector" form, look for a
   header field. `debug trace show` lists "Headers seen" and the User-Agent per app. Note the answers in README.

3. **Pair the second laptop.** On the hub: `mcp-gateway pair`. On the laptop: `mcp-gateway join <URL> <CODE>`
   (or `./install.sh --role node --hub <URL> --code <CODE>`). After the second device, `mcp-gateway devices list`
   on the hub says `multi-device: ON`. Give them names: `mcp-gateway devices rename <id> "Laptop 2"`.

4. **The popup picker on two machines.** Start a NEW chat in claude.ai, ask "run `hostname`". The first answer
   is a refusal with a session code (nothing ran), and a popup "Use THIS computer for a new chat?" appears on every
   online computer. Click it on the laptop you are using and let the AI try again. Good: the answer shows that
   laptop's hostname and ends with "Ran on Laptop 2 (chosen on the popup there)", and the other popup closes.

5. **Nobody answers.** New chat in a browser, ask again, ignore the popups. Good: nothing runs; the AI asks you
   which computer (it may mention the one this sign-in used last, as a suggestion only). Answer "Laptop 1".
   Good: it calls devices_use and runs there.

6. **device_whoami in Claude Desktop.** `mcp-gateway desktop --whoami-only` on that laptop (from a terminal, not
   inside Claude Desktop). New chat, ask "run `hostname`". Good: no question; the AI calls device_whoami with the
   session code, then runs on that laptop ("reported by device_whoami").

7. **The activity hint never chooses.** On each laptop: `mcp-gateway devwatch status` while you chat in a browser
   on ONE of them. Good: that one shows a high score (ai-busy, input-recent), the other a low one, and
   gateway_status on the hub shows both. A new chat is still refused until it says where it is.

8. **Scoped connector.** `mcp-gateway connect devices` on the hub. Add the "Laptop 1 only" URL as a second
   connector in claude.ai. A chat using it must run on Laptop 1 only, and refuse "use Laptop 2" with
   "this connector is limited to Laptop 1".

9. **Hub restart keeps the chat's computer.** Mid-chat, on the hub: `mcp-gateway restart`. Ask again in the same
   chat. Good: it still runs on the same laptop, no popup ("Ran on Laptop 2").

10. **Health.** `mcp-gateway doctor` on every computer: ALL GOOD, with the multi-device lines. If you tried the
    optional proxy or Windows, read their lines carefully: both are marked untested.
