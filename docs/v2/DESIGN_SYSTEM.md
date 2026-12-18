# Aurora design system

## Composition

A slim workspace rail frames one continuous background. The header identifies
the active view and labels the demo. The greeting and fixed sample date lead
into a single glass command field with suggested prompts. Recommendations and
the daily agenda share the main grid. Counts and role links come from the same
catalogue and event IDs. The date, scores, employers and candidate are fictional.

The paper-plane mark and geometric company symbols are local SVG components.
The decorative ribbon samples a tilted, twisted figure eight with a graded
cross-section and fine edge lines. Canvas draws once per Overview mount.
It takes no input, has reserved space and is hidden from assistive technology.
The greeting and command field work when a 2D context is unavailable.

## Tokens

Use frontend/src/styles/theme.css for shared values. CSS color-scheme and
light-dark() resolve dark, light and system choices. Dark is the first-run
default. The system setting tracks OS changes. Storage failures leave the
preference usable in memory.

| Purpose | Variables or convention |
| --- | --- |
| Canvas, rail and elevation | --bg, --nav, --surface, --elevated, --field, --quiet, --hover |
| Ambient light and emphasis | --ice, --tint, --accent, --active |
| Typography | --font, --small, --body, --title, --text, --secondary, --muted |
| Boundaries and keyboard focus | --line, --edge, --focus |
| Status | --success, --warning, --error with labels or icons |
| Rhythm and shape | --pad, --gap, --radius, --radius-sm |
| Depth and motion | --shadow, --float-shadow, --ease |

Use local Segoe UI Variable Text, Segoe UI and system sans-serif fallbacks.
Body text starts at 14px. The greeting scales with space. The desktop body
uses 20px internal padding and a 14px list gap, tightening to 15px and 12px
on phones. The glass class provides surface, edge, radius and shadow.
Action variants are maintained with the shadcn-vue Button. Dashboard CSS
contains role, timeline and command styles. Layout and panel styles handle
navigation, dialogs, feedback and error states.

## Responsive and accessible behavior

- The sidebar collapses to a rail on desktop. At 900px and below the same
  navigation opens in a modal drawer. The main grid stacks at 740px.
  A container query moves the score beneath role metadata in narrow lists.
- A narrow dashboard puts the ribbon beside the date and lays out prompts
  in two columns. Compact assistant prompts scroll within their own row.
  The small-screen panel opens against the lower edge. The main page keeps
  vertical scrolling available.
- A skip link, visible focus rings, real buttons and links, labelled inputs,
  a dialog with an accessible name and native focus containment, Escape and
  focus return support keyboard use. Ctrl+K or Command+K opens quick search.
  Enter chooses the first match. Use / outside an editor for the assistant.
- Input is rendered as text. A status region announces bookmark changes.
  The conversation has a labelled log. Clear requires confirmation.
  Loading and error feedback replace the list until the local read succeeds.
- CSS transitions use 160ms easing. Assistant entries use a short fade and
  five-pixel offset. Reduced motion disables transitions and initial entry
  movement. There is no ongoing decorative animation.

[Validation and limitations](PHASE_3A_REPORT.md) records the tested browser,
viewports, synthetic journeys and accessibility coverage.
