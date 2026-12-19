# Aurora design system

## Composition

A slim workspace rail frames one continuous background. The header identifies
the active view and labels the data source. The greeting and date lead
into a single glass command field with suggested prompts. Recommendations and
the daily agenda share the main grid. Counts and role links come from the same
catalogue and event IDs. The demo uses fictional data. Local mode shows the server
clock, timezone and confirmed facts, with absent values omitted or labelled.

The paper-plane mark and geometric company symbols are local SVG components.
The decorative ribbon samples a tilted, twisted figure eight with a graded
cross-section. Phase 3B removes the noise and overlaid edge strokes. A continuous
320 by 32 mesh interpolates light, colour and reflections across shared edges.
Canvas fits the available space at a minimum 2.5 times CSS resolution, scaling
with pixel density up to 1464 by 738 pixels. Four finite batches render offscreen
before a single bitmap update. A change of backing size cancels pending work.
Unmount disconnects the observer. There is no idle animation loop.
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
  Enter chooses the first match. On Overview, / focuses the command bar.
  Connected mode uses it for local search.
- Input is rendered as text. A status region announces bookmark changes.
  The conversation has a labelled log. Clear requires confirmation.
  Loading and error feedback replace the list until the local read succeeds.
- CSS transitions use 160ms easing. Assistant entries use a short fade and
  five-pixel offset. Reduced motion disables transitions and initial entry
  movement. There is no ongoing decorative animation.

The command bar, navigation, selectors, floating feedback and modal headings
use restrained shadows and translucent fills. Filter support gates the 7–9px
blur effects. Opaque surfaces retain contrast where filtering is unavailable.
Secondary labels, time, skills and match badges use larger, higher contrast
type. The mobile layout reserves safe-area space and gives primary controls,
chips and bookmarks 44px targets. Loading, pressed, focus, disabled and error
states use outlines, text or icons alongside colour.

See the [Phase 3A baseline](PHASE_3A_REPORT.md) and [Phase 3B review](PHASE_3B_REPORT.md)
for native browser zoom, viewports, synthetic journeys and accessibility coverage.

## Phase 3H patterns

Preserve the 3B Aurora ribbon, paper plane, dark and light surfaces, system theme, rounded controls and focus tokens. Keep the ribbon decorative, bounded by the existing canvas limits and independent of business state. Do not add continuous effects or third-party assets to data screens.

Use one priority and recent activity surface, explicit time scope and labels for unknowns. Comparison highlights differences and retains text labels. The board scrolls within its own region and offers List. Calendar dots supplement counts and event text. Form controls wrap and confirmation labels include the checkbox in the target. Status, selection, errors and holds always include words. Use a native dialog for modal work and a nonmodal desktop dialog for the assistant dock. A short viewport can scroll the composer independently. The full-screen view respects safe areas. Theme and density controls stay separate from stored candidate facts.
