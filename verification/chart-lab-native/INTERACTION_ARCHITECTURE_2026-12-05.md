# QT-CL-26-07 — Chart Lab interaction architecture (design proposal, not deployed)

Date: 2026-12-05. Founder feedback: actual iPhone screen is cramped, commands consume the canvas, Office continuity is missing. Preserve working v0.3 deployment at 23e815f5fe845e9ebe5019be03c197450592d5c6 and backend cb5ee2e50c670928af9d657f9dbb37680c81b175. No new service, provider, paid AI, trading or remote configuration changes.

## Observed implementation
- index.html is a form-like page with fixed 260px mobile chart, large wrapped button groups, fixed SMA25 buttons, full session ID, raw JSON evidence/object dumps.
- renderer.js disposes and recreates the chart on render. Viewport continuity and direct editing require a stable renderer adapter; do not assert these already work.
- Existing Office has field/lab/office navigation, typography and detail panels; current dark Chart Lab is visually separate. Use shared shell and theme tokens. Keep existing auth routes and organization board.
- Current remote operations take seconds; pan, zoom, crosshair, tool selection, selection preview and panel changes must be local, not HTTP round trips.

## Product definition
A chart research document editor, not a trading terminal or a button dashboard. Four layers: immutable source/evidence snapshot, computed indicators, editable semantic research objects, presentation/view state. Distinguish market observation, computed value, hypothesis and AI proposal. Anchor objects to symbol, source/as-of, timeframe and time/price or interval; not screen pixels. Record author, revision, provenance and confidence where meaningful. Never silently map incompatible data or adjust prices. Preserve existing session/event IDs; no destructive schema migration.

## Reference patterns
- TradingView: time/price navigation, compact chart toolbar, indicator search, object tree, magnet snapping, layouts. https://www.tradingview.com/support/solutions/43000746464-getting-started-with-supercharts/
- Rhino: viewport, command prompt/history, object snaps, layers/properties. https://docs.mcneel.com/rhino/9/help/en-us/user_interface/rhino_window.htm
- AutoCAD: selection and grips, typed command, contextual properties. https://help.autodesk.com/cloudhelp/2026/ENU/AutoCAD-LT-DidYouKnow/files/GUID-94C065AB-FF9E-4752-B778-23D2FBB87E18.htm
- Illustrator/Photoshop: contextual properties and tool palettes, not every action on permanent toolbar. https://helpx.adobe.com/illustrator/desktop/get-started/learn-the-basics/properties-panel-overview.html
- Figma: selectable objects, layers, properties and canvas comments. https://help.figma.com/hc/en-us/articles/360039832014-Design-prototype-and-explore-layer-properties-in-the-right-sidebar
- Procreate: canvas-first touch experience and compact invocation of commands. https://help.procreate.com/procreate/handbook/interface-gestures/interface

## Interaction grammar
Navigate (default, pan/pinch) -> select -> inspect -> edit or invoke action -> preview -> commit -> undo/redo as compensating events. Never mix navigation and drawing unintentionally. Tool state clearly visible with cancel, selection handles large enough for touch, snap to candle OHLC/time or indicator optional. Context actions depend on selection. One typed command palette with search/autocomplete/parameters and Korean aliases; deterministic supported commands before AI proposals. Do not invent unsupported indicators or treat natural-language text as executable. AI proposals are editable objects, with human acceptance/rejection, before/after diff and source-linked evidence. No silent execution.
Mobile: compact shared breadcrumb/header, symbol/timeframe selector, chart filling remaining dynamic viewport, minimal dock (select, draw, indicators, layers, commands/research); properties/command/AI as dismissible bottom sheet with canvas context retained. Fullscreen/landscape focus mode. Hide raw JSON/session IDs in diagnostics; retain synthetic/no-trade/mock AI status. Legend collapsible, crosshair details on demand. Desktop: same document model, compact toolbar, central chart, collapsible layer/inspector panels, command/research panel, optional multiple synchronized views later.
Research continuity: from market/portfolio/watchlist open selected symbol/research document, return to originating Office context; selected research evidence can become a proposed research task/case with approval and provenance, never automatic trade or promotion. For now only fixture mode; links to unavailable data explicitly locked.

## Work packages (proposed)
P0 UI shell and stable KLineChart instance: preserve viewport and selection on unrelated changes; local interactions; shared theme and navigation; mobile full-height layout; compact indicator chooser that exposes only actual supported periods. Preserve all existing operations, provide keyboard and touch alternatives.
P1 semantic selection/objects/layers/properties, deterministic command registry/undo and redo; immutable snapshots and server revision conflict checks; do not overwrite v0.3 state. Research results presented as cards/evidence and anchors, not raw JSON.
P2 connected Office research documents and workflow; actual market data and model integration remain gated by data rights, provenance, costs and authority.
P3 user research comparison (mobile portrait/landscape, desktop, accessibility), performance, audit, regression and rollout. No deployment before acceptance; use separately pinned candidate and explicit rollback.

## Proposed measurable acceptance (targets, not evidence)
- 390x844 CSS viewport: canvas at least 60% of usable app height in focus/default chart mode, with browser chrome/safe area excluded from denominator and keyboard excluded; no horizontal overflow at widths 320/390/430; 44px target areas; visible focus, readable contrast, no full-screen-only gesture trap.
- Open indicator chooser in one action, add any supported SMA period without separate per-period buttons; remove via layer/selection; timeframe changes through compact selector; cancel selection without mutating; pan/zoom never sends research writes.
- Local input feedback target p95 <=100ms on specified test device; remote command status visible and duplicate writes prevented; viewport retained across indicator/research changes, explicit reset only when appropriate.
- Test actual iPhone Safari (not inferred from Chromium emulation), desktop and landscape; include old Office login/logout and org board, all v0.3 API operations and persistence regression, no external AI/orders or real market data. Measure before/after viewport area, action counts, latency and failures. Keep current deployment unchanged while UI candidate is developed.
