# Changelog

## 2.2.0

- Deliveries: marking a delivery as arrived or not arrived is much faster, and the per-row buttons fit in the row.
- New: automatic update check. On launch (at most once a day) the app asks GitHub for the newest release and, if there is a
  newer one, offers it. It asks before installing and checks the download against the release checksum. It can be turned off
  in Settings. This works from 2.2.0 on; anyone on 2.1.0 or older downloads 2.2.0 by hand once.
- New: macOS beta, for Apple Silicon only. It is unsigned.

## 2.1.0

- Failed web fetches (server feeds and area events) are retried after the normal 5 minutes instead of after 1 minute.
- The "Log source" row moved from the top of the window into Settings, giving the tabs more room.
- Deliveries: each delivery now has its own "Arrived" and "Not arrived" buttons, so one click marks it.

Thanks to community feedback.

## 2.0.1

- New icon: an iron shield with a forged, glowing W, a hammer and a quill, on a transparent background. It is used for the
  exe, the window, the taskbar and the tray.
- Animals: examining the same named creature again now updates its existing row (last seen and any changed details)
  instead of adding a new line. Unnamed animals are still listed one row per examine. Named duplicates from earlier logs
  are merged when the logs are read.

## 2.0.0

- New look: a blackened-iron frame (title banner "WurmCompanion, by KingTren", header, tab bars and status bar) around
  aged-parchment pages with dark ink text and ember accents. Small icons on the tabs. The earlier looks stay available in
  Settings > Look.
- Skills tab redesigned.
- Area events fill in on their own from the shared server-message archive, with the official server feed as fallback.
- Affinities now show the food that gave the insight.
- Removed the Materials tab.
- Removed the Items tab and the Prices tab from the Journal until a more reliable way to gather that data is found.
  Their Trade logs are no longer read.
