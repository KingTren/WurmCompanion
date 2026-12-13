# Wurm Companion audit — sources, guessing, public-release readiness
Date: 2026-12-10 (America/Denver). Status values: verified / removed / shown-as-unknown / open.

## Info tab
| Feature | Value | Source | Status |
|---|---|---|---|
| Wurm clock speed | 8x real time; 1 Wurm day = 3 real h; year = 336 Wurm days = 42 real days | https://www.wurmpedia.com/index.php/Wurm_Universe | verified (test_550) |
| Starfall names / weekdays | Diamonds..Silence; Ant..Awakening | Wurmpedia Harvest calendar + Wurm Universe | verified (test_550) |
| Harvest table (20 crops, starfall + week) | see wurmcompanion/core/info/calendar.py HARVESTS | https://www.wurmpedia.com/index.php/Harvest_calendar | verified, matches exactly (test_550) |
| Harvest window length | 28 Wurm days from day 1 of the listed week | WurmNode https://www.wurmnode.com/tool/harvests (Wurmpedia gives only the week and says +/- 2 weeks) | verified against WurmNode; shown as approx, Wurmpedia +/- 2 weeks cited |
| Season starts | Spring wk3 Diamonds (day 14), Summer wk1 Leaf (day 84), Autumn wk4 Raven (day 245), Winter wk2 Silence (day 315) | Wurmpedia Wurm Universe | corrected: Summer was day 59.5 (WurmNode), now 84; other three were week start + 3.5 days (WurmNode), now week starts |
| Clock anchor | one anchor; later readings are sanity checks; resync + warning if off by > 120 real s; shows source + age | official stats "Wurm Time" / _Event "It is ..." line | verified behaviour (test_550) |
| Harvest log confirmation | harvest / not-ready / too-early lines recorded with the calendar prediction | user's _Event log | added |
| Players online | official stats.xml/html, WurmNode fallback | official server pages | verified (existing tests) |
| Currency | bank / marks / rift from /balances lines | user's _Event log | verified (user data) |
| Upkeep: tile | 20 i per deed tile per month | Wurmpedia Settlement, cost breakdown | verified |
| Upkeep: perimeter | 5 i per perimeter tile; first 5 tiles free | Wurmpedia Settlement, Perimeter | corrected: free 5 tiles were charged before |
| Upkeep: guards | Freedom 1 s each; Epic starts at 1 s and adds 0.5 s per additional guard | Wurmpedia Settlement / Spirit Templar | implemented as selectable Freedom or Epic rules |
| Upkeep: citizens | limit = deed tiles / 11; doubled above limit with Unlimited citizens | Wurmpedia Settlement, Citizens + settings | corrected: limit now computed, user-entered limit removed |
| Upkeep: minimum | 1 s per month | Wurmpedia Settlement | verified |
| Upkeep: days left from fund | month = "30 days" (Wurm or real not stated) | Wurmpedia Settlement | shown as months covered only; days conversion removed |

## Tools
| Feature | Value | Source | Status |
|---|---|---|---|
| Alerts: guessed default rules (Unique spotted, Hungry, Thirsty) | guessed regexes | none | removed (also dropped from saved rules) |
| Session | counts from user's event log; labels are display names for parsed event ids | user's log | verified |
| Skills | gains from _Skills log | user's log | verified (user data) |
| Timers presets | estimate durations (forge fuel 2 h, crops 24/72 h, breeding 72 h, food 24 h) | none for durations | removed in Companion: only presets that start from a real log line are offered (Forge: add fuel, Care for {1}); user sets every duration |
| Market | trades from event log + manual sales | user's log | verified (user data) |

## Journal (1.1)
| Feature | Value | Source | Status |
|---|---|---|---|
| Deliveries | wagoner notice, 'Delivery accepted from/by', set up / cancelled, crate security seal examine | user's _Event log | verified wording; arrival is not logged, so it is a manual tick |
| Mail | imps notice, 'You have no mail', spirit cottage sent / available | user's _Event log | verified wording |
| Bank at acceptance | 'You now have ... in the bank' / 'Bank balance' within 3 s of an acceptance | user's _Event log | verified wording |
| Trade prices (page set aside, not shown; Trade logs no longer read) | tolerant price parser (1.5s, 3c/kg, 1s 50c, 30-35s low end); price matched to the search word by segment | user's Trade log | heuristic - full message shown |
| Affinity food | 'You think the X might give you more of an insight about Y!' / 'You suddenly realise ...' | user's _Event log | verified wording; food linked within 5 min |
| Inspiration / rarity | 'You have a moment of inspiration', rare/supreme/fantastic examine | user's _Event log | moment + rare verified; supreme/fantastic Wurmpedia wording |
| Animals | own examine block (traits, colour, parents, brand, care) | user's _Event log | verified wording; name only from a smile/lead line just before; pregnancy/birth Wurmpedia wording |
| Bank ledger | balance readings + nearest cause line within 10 s | user's _Event log | cause is a guess, labelled as such |
| Item QL history (Items page set aside, not shown; no longer parsed) | examine 'Ql: x, Dam: y' | user's _Event log | verified wording |
| Friends online | 'is logged in / has logged in on S', 'lost link', 'left the world' | user's _Friends log | verified wording |
| Deed disband | 'X will disband in T.' / disbanding stopped | user's _Event log | verified wording; pops up + sound |
| Area events | "The settlement of X has just been founded by Y.", "... has just been disbanded[ by Y].", "The <creature> has been slain.", disband warnings | official server message feed https://<server>.game.wurmonline.com/battles/server_feed.xml (last 50 messages, cleared at restart; stored locally) + user's _Event log | feed wording verified live; also the '... slayed The <creature>' line listing the slayers |
| Prayer cooldown timer | minutes from 'You can gain Faith from praying again in N minutes' | user's _Event log | verified |
| Meditation cooldown timer | duration in the game message when it states next skill eligibility | Wurmpedia Meditating + event log | uses logged duration; does not invent a 30-minute fallback |
| Sermon cooldown timer | 3 h for the sermon-giver | Wurmpedia Sermon | role-specific; listener's 30-minute alignment timer is not modeled |
| Animal pregnancy estimate | examine text varies with Animal Husbandry skill; some servers differ | Wurmpedia Animal husbandry + examine logs | preserve the estimate text; no fixed birth-time timer |
| Mining wall cues | wall-nearly-open / wall-breaks lines; map position is user selected | Wurmpedia Mining / Mining warnings + event log | optional map assist, off by default, applies only at user-selected position |

## Map / Deed
| Feature | Value | Source | Status |
|---|---|---|---|
| Deed: how to export a .MAP | settlement token → Settlement tab → Settlement Plan → Export (bottom right); file deed.<Deed_Name>.YYYYMMDD.HHMM.MAP in the Wurm folder | — | shown in Deed empty state, How-to button/dialog, and FirstRun tip |
| Deed tile/object names, orientation | Deed Planner 3.1.1 data (Apache-2.0), DP2 (MIT) | Deed Planner | verified earlier |
| Map terrain/topo rendering | shaded relief from heightmap | wurmmaps heightmap | rendering style, not a game value |
| Deed upkeep size from export | deed line rectangle | game .MAP export | verified earlier |

## Public release
| Item | Status |
|---|---|
| Personal names/paths in Companion code | none (checked with the release grep gate) |
| First-run setup asks Wurm folder + character | added FirstRunDialog; nothing is read from any other program's settings; the Wurm folder may be filled in by auto-detect on this computer |
| One-file build | dist: one WurmCompanion.exe, optimize=2 (docstrings stripped), bytecode only |
| Single instance | a second normal launch raises the running window and exits; crash log in %APPDATA%\WurmCompanion\crash.log |
| THIRD_PARTY: Deed Planner licence | added Apache-2.0 / MIT |
| THIRD_PARTY: Wurmpedia licence | Wurmpedia copyright page does NOT state CC; says authors keep rights, includes GFDL. Credited with links, no text bundled; the in-app credit no longer says CC BY-SA |
| Network | UA set via paths.user_agent; stats refresh >= 120 s, every 180 s; map data cached, user-triggered |
