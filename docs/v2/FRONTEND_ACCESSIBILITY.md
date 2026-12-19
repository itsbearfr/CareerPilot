# Aurora accessibility review

The target is WCAG 2.2 AA. The checks below cover the tested states. Browser automation cannot establish full conformance.

## Automated and visual checks

- The 15-test production suite includes 14 axe invocations per engine. It covers light and dark demo and connected fixtures, mobile navigation, opportunity details, search, assistant and keyboard control. The same tests ran in Chromium, Firefox and WebKit. Connected fixtures in this suite intercept requests.
- An additional **36 live loopback scans** exercise Overview, Discover, Companies, Saved, Applications, Calendar, My profile, Settings and Assistant at 1440 and 390 CSS pixels, both themes. The first pass found duplicate banner landmarks in the desktop assistant. The dock now uses ordinary containers within the named dialog. The repeat had no reported axe violations. Automated contrast checks have limits on translucent surfaces and gradients.
- The same nine surfaces produced 198 geometry checks across dark and light. Screen sizes were 1920×1080, 1440×900, 1366×768, 1280×720, 1024×768, 768×1024, 551×900, 430×932, 390×844, 360×800 and 320×700. The check includes document width and visible headings, controls and main regions. Exclude intentionally clipped screen-reader text. Board lanes scroll within a region. List and the record action form are alternatives.
- On the local host Chromium used actual tab zoom at 100%, 125%, 150% and 200% on a 1440×900 viewport. Six screens in two themes produced 48 checks with no document overflow. The only flagged heading was an intentionally visually hidden heading on Discover. See private/phase3-final for zoom captures and measurement JSON.

## Keyboard and interaction

The skip link focuses main. An explicit tab index keeps the link reachable in the tested Windows WebKit port. Ctrl+K or Command+K opens search. Slash focuses the home command. Alt+J opens the connected assistant. Escape closes a modal or focused dock. Profile and settings triggers provide explicit return focus for browsers that skip click focus. Search and the assistant use native dialogs for modal focus. The full view provides a conversation list, persistent composer and readable context switch.

Tested opening a long role, Escape and return focus, keyboard navigation through the drawer to a held case, absence of a mutation form there, back navigation, a separate keyboard-opened manual transition, text input, draft and assistant history. Automated tests check alerts, live status regions, labels, accessible names, motion preference and no executable retrieved markup. Confirmation labels wrap with a 44px minimum target, with mobile command and navigation targets enlarged. Some compact calendar cells are smaller than 44px.

Outstanding manual review includes a screen reader with meaningful data, highly customized text spacing, physical mobile keyboards and assistive switch controls. WebKit on Windows does not establish Safari or iOS behavior. The local automated suite does not cover every provider state or device.
