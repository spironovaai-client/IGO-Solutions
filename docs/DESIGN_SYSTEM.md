# Design system

All tokens live in `app/static/css/variables.css`. The components in `style.css` use only these tokens.

## Logo

- The source is the supplied emblem: a circular "iG" swoosh in blue and orange with a silver ring.
- For transparency, the emblem was cut out on its exact circle (centre 621,597; radius 531.5) with an anti-aliased mask. It is otherwise unmodified.
- Generated files are in `app/static/images/branding/`: WebP and PNG at 64–1024 px, the favicon, the Apple touch icon, a maskable icon and the OG image.
- The navigation shows the emblem next to a text label, "IGO Solutions" (Manrope 800 and 600). The brochure's "igo Solutions" wordmark has **not** been recreated, and a vector wordmark has been requested.
- Do not recolour, stretch, rotate (except in the subtle hover tilt), or place the emblem on busy imagery.

## Colour

Colours were sampled from the emblem, then tuned for WCAG 2.2 AA. Contrast ratios below are against white unless noted.

| Token | Hex | Role | Contrast |
|---|---|---|---|
| `--igo-navy` | `#12336E` | Headings, primary dark sections, secondary buttons | 12.2:1 |
| `--igo-dark` | `#0A1F3F` | Hero base, footer | 16.4:1 |
| `--igo-cobalt` | `#053392` | Deep logo blue, gradients only | 11.1:1 |
| `--igo-blue` | `#0277C4` | Icons, fills, active tab | 4.7:1 (fills and large UI only on light backgrounds) |
| `--igo-blue-600` | `#0369AE` | Link text | 5.8:1 (5.5:1 on `--igo-light`) |
| `--igo-blue-bright` | `#18A0F0` | Accents on dark | 5.7:1 on dark |
| `--igo-sky` | `#9FC9E8` | Decorative; secondary text on dark | 9.4:1 on dark |
| `--igo-gold` | `#FDA50F` | Highlights on dark, eyebrows on dark | 8.3:1 on dark |
| `--igo-orange` | `#F7820C` | Primary CTA background (**navy text on top**, 6.4:1) | 2.6:1: never use for text on white |
| `--igo-orange-700` | `#B9530A` | Orange text on light backgrounds | 4.9:1 |
| `--igo-text` | `#233247` | Body copy | 13.0:1 |
| `--igo-text-muted` | `#5A6A80` | Secondary copy | 5.5:1 |
| `--igo-text-on-dark` | `#C5D3E6` | Body copy on navy or dark | 8.0:1 on navy |

**Proportions:** roughly 60% white and light neutrals, 30% navy and ocean blue, 10% orange and gold. Orange is reserved for primary calls to action, accent lines, markers and key figures.

**Gradients:** `--igo-hero-gradient` (navy depth), `--igo-blue-gradient` (icon badges), `--igo-orange-gradient` (CTAs, accent bars) and `--igo-text-gradient` (highlighted headline words on dark backgrounds only).

## Typography

Fonts are self-hosted variable WOFF2 files (Latin subset) with `font-display: swap`, and are preloaded.

| Role | Font | Size token |
|---|---|---|
| Display (home hero) | Manrope 800, −0.035em | `--fs-display` clamp(2.4rem → 4.4rem) |
| H1 (page hero) | Manrope 800 | `--fs-h1` clamp(2.25rem → 3.6rem) |
| H2 (section) | Manrope 800, −0.025em | `--fs-h2` clamp(1.875rem → 2.875rem) |
| H3 (card) | Manrope 800 | `--fs-h3` clamp(1.2rem → 1.45rem) |
| Lead | Inter 400 | `--fs-lead` clamp(1.0625rem → 1.25rem) |
| Body | Inter 400, line-height 1.65 | 1rem |
| Eyebrow | Inter 700, uppercase, +0.14em, orange rule | 0.8125rem |

## Layout and spacing

- Container: Bootstrap `.container`, maximum 1320px. Side gutters scale fluidly (`--gutter`: 16px on phones, 24px on desktop).
- Section rhythm: `--section-y`, clamp(4.5rem → 8.25rem).
- Radii: 10, 16, 24 and 32px, plus pill (999px).
- Shadows: `--shadow-sm`, `--shadow`, `--shadow-lg`, `--shadow-glow` (blue hover) and `--shadow-orange` (CTA).

## Components

`macros.html` provides the reusable components:

| Macro | Purpose |
|---|---|
| `page_hero` | Navy hero with breadcrumbs, swoosh arcs, eyebrow, H1, lead and optional aside or call content |
| `section_head` | Eyebrow, H2 and lead |
| `btn` | Button variants `primary`, `secondary`, `outline-light` and `ghost`, with an animated arrow |
| `service_card` / `product_card` / `feature_card` / `news_card` / `tender_card` | Cards |
| `stat` | Animated counters; ranges are shown as static text |
| `check_list` | Checklists |
| `status_badge` | Vacancy and tender status |
| `cta_band` | Closing call-to-action section |
| `placeholder` / `review_panel` | Review-mode markers for missing content |
| `product_visual(product)` | Original SVG interface illustrations, in `components/product_visual.html` |

## Motion

- Libraries: GSAP 3.15 with ScrollTrigger, Lenis 1.3, lottie-web 5.13 (light build), and Three.js 0.186 (lazy-loaded on the About page only).
- **Only `transform` and `opacity` are animated.** Durations are 0.5–1.1s, and the easing is `power3.out` or `--ease-out`.
- Content is hidden for an entrance animation only when JavaScript is running and the visitor allows motion. A 2.5s safety timer reveals everything if GSAP fails to load.
- `prefers-reduced-motion: reduce` disables Lenis, GSAP entrances, loops, the marquee, the globe and Lottie. The static SVG fallbacks remain.
- Ambient loops (the crane cycle, network pulses and the globe) pause when off-screen.
- After an element is revealed its inline styles are cleared, so CSS hover effects (lift, glow, orange bar) keep working.

## Accessibility rules

- Every page has one `<h1>`, landmark regions and a skip link.
- Focus is shown as a 3px orange outline, gold on dark backgrounds.
- Desktop dropdowns are keyboard operable through Bootstrap. The mobile menu is an off-canvas panel with a focus trap. Without JavaScript the menu renders inline.
- The product showcase follows the WAI-ARIA tabs pattern (arrow keys, Home and End). Without JavaScript, all panels are shown.
- Decorative SVG, canvas and Lottie elements are marked `aria-hidden`. Their information is always available as text, for example the country list next to the globe.
- Form errors appear inline, are linked with `aria-describedby`, and are summarised in a focused alert.
