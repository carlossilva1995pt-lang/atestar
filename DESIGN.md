---
name: Atestar
description: Where fuel is cheapest in mainland Portugal right now, and why prices change.
colors:
  ink: "#16352a"
  ink-soft: "#557066"
  ink-body: "#35564a"
  paper: "#ffffff"
  mint: "#eff9f3"
  mint-deep: "#d8f2e2"
  hairline: "#dcebe2"
  field-edge: "#8fb3a1"
  chip-edge: "#b5d3c3"
  pump-green: "#0b8043"
  pump-green-pressed: "#096b38"
  forest: "#07592f"
  leaf: "#18a558"
  amber: "#9a5b00"
  amber-wash: "#fff1d6"
  caution: "#8a5200"
  caution-wash: "#fff3dc"
  alarm: "#b3261e"
  alarm-wash: "#fdecea"
  part-isp: "#af6000"
  part-carbon: "#7a5cd0"
  part-vat: "#2974d0"
  map-ground: "#e6f1ea"
  neutral-wash: "#f3f6f4"
  meter: "#6fcf97"
  best-ring: "#ffc65c"
  amber-edge: "#e3ae4f"
  alarm-edge: "#e7a39d"
  you-are-here: "#1769e0"
typography:
  display:
    fontFamily: "Overpass, system-ui, sans-serif"
    fontSize: "clamp(27px, 4vw, 40px)"
    fontWeight: 800
    lineHeight: 1.1
    letterSpacing: "-0.025em"
  headline:
    fontFamily: "Overpass, system-ui, sans-serif"
    fontSize: "24px"
    fontWeight: 800
    lineHeight: 1.25
    letterSpacing: "-0.02em"
  title:
    fontFamily: "Overpass, system-ui, sans-serif"
    fontSize: "20px"
    fontWeight: 750
    lineHeight: 1.25
    letterSpacing: "-0.01em"
  figure:
    fontFamily: "Overpass, system-ui, sans-serif"
    fontSize: "25px"
    fontWeight: 800
    lineHeight: 1.15
    letterSpacing: "-0.02em"
    fontFeature: "tnum"
  body:
    fontFamily: "Overpass, system-ui, sans-serif"
    fontSize: "17px"
    fontWeight: 400
    lineHeight: 1.45
    fontFeature: "tnum"
  label:
    fontFamily: "Overpass, system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 650
    lineHeight: 1.3
  meta:
    fontFamily: "Overpass, system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.45
  small:
    fontFamily: "Overpass, system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.4
  caption:
    fontFamily: "Overpass, system-ui, sans-serif"
    fontSize: "13px"
    fontWeight: 600
    lineHeight: 1.3
  pin:
    fontFamily: "Overpass, system-ui, sans-serif"
    fontSize: "12px"
    fontWeight: 600
    lineHeight: 1.2
rounded:
  pill: "99px"
  panel: "18px"
  box: "14px"
  control: "12px"
  tile: "9px"
  segment: "6px"
spacing:
  xs: "6px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "24px"
  2xl: "32px"
components:
  button-primary:
    backgroundColor: "{colors.pump-green}"
    textColor: "{colors.paper}"
    typography: "{typography.label}"
    rounded: "{rounded.control}"
    padding: "4px 22px"
    height: "50px"
  button-primary-hover:
    backgroundColor: "{colors.pump-green-pressed}"
  button-secondary:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "4px 22px"
    height: "50px"
  chip:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    typography: "{typography.label}"
    rounded: "{rounded.pill}"
    padding: "0 15px"
    height: "44px"
  chip-selected:
    backgroundColor: "{colors.pump-green}"
    textColor: "{colors.paper}"
  input:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "8px 14px"
    height: "50px"
  nav-link:
    textColor: "{colors.ink-soft}"
    rounded: "{rounded.pill}"
    padding: "0 16px"
    height: "44px"
  nav-link-current:
    backgroundColor: "{colors.mint-deep}"
    textColor: "{colors.forest}"
  answer:
    backgroundColor: "{colors.mint}"
    textColor: "{colors.ink}"
    rounded: "{rounded.panel}"
    padding: "20px"
  card:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.panel}"
    padding: "16px"
  notice-warn:
    backgroundColor: "{colors.caution-wash}"
    textColor: "{colors.caution}"
    rounded: "{rounded.box}"
    padding: "14px 16px"
  tag:
    backgroundColor: "#f1f5f3"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
    padding: "2px 10px"
  outlook-strip-down:
    backgroundColor: "{colors.mint}"
    textColor: "{colors.ink}"
    padding: "10px 16px"
  outlook-strip-up:
    backgroundColor: "{colors.amber-wash}"
    textColor: "{colors.ink}"
    padding: "10px 16px"
---

# Design System: Atestar

## Overview

**Creative North Star: "The Calm Co-driver"**

Atestar sits beside the driver and says one clear thing: where to fill up, and whether to do it now or
wait. It speaks first and explains only when asked. Every screen opens with that answer in a soft mint
panel, large and green, and keeps the reasons, sources and details one tap below, in plain
European Portuguese.

The look is white paper with mint and a single confident green. It is quiet so the numbers can be
loud: prices are set big, heavy and tabular, always with their source and time beside them. Colour
means something every time it appears: green is "cheaper" or "go", amber is "dearer" or "fill up
first", red is reserved for something wrong. Surfaces stay flat; only things that float above the
page, such as forms, popups and map controls, lift with one soft, green-tinted shadow.

Atestar must never look like a finance dashboard (dense charts, dark panels, red/green tickers,
percentages everywhere), a government form (grey, bureaucratic, small text) or a generic SaaS
template (gradients, glassy cards, stock illustrations, marketing heroes).

**Key Characteristics:**
- One answer first, in a mint panel, before anything else.
- One green, used for meaning, not decoration.
- Big tabular numbers with their source and time.
- Rounded, friendly shapes; pills for choices, soft rectangles for content.
- Flat surfaces; a single soft lift for floating elements.
- Touch targets of at least 44px everywhere.

## Colors

A white and mint palette carried by one pump green, with amber and red held back for meaning.

### Primary
- **Pump Green** (#0b8043): the one action and "cheaper" colour: primary buttons, selected chips,
  the cheapest prices, links and key figures. Pressed and hover state: **Pump Green Pressed**
  (#096b38).
- **Forest** (#07592f): green text on mint, such as the current tab and mid-range price labels.
- **Leaf** (#18a558): focus rings and progress lines only.

### Neutral
- **Ink** (#16352a): all main text; a green-black, never pure black.
- **Ink Soft** (#557066): secondary text, metadata, sources and times.
- **Ink Body** (#35564a): longer explanatory text inside mint panels.
- **Paper** (#ffffff): the page and every card.
- **Mint** (#eff9f3): answer panels, the footer, hover washes and the "prices going down" strip.
- **Mint Deep** (#d8f2e2): the current tab, selected list rows, icon wells.
- **Hairline** (#dcebe2): dividers and card borders.
- **Field Edge** (#8fb3a1) and **Chip Edge** (#b5d3c3): borders of inputs and of unselected chips.

### Signals
- **Amber** (#9a5b00) on **Amber Wash** (#fff1d6): dearer prices and the "prices going up" strip.
- **Caution** (#8a5200) on **Caution Wash** (#fff3dc): warnings, such as delayed data or old rates.
- **Alarm** (#b3261e) on **Alarm Wash** (#fdecea): errors and suspicious prices only.

### Price parts (Preço tab only)
- **Pump Green** for product and margins, **ISP Orange** (#af6000), **Carbon Violet** (#7a5cd0) and
  **VAT Blue** (#2974d0). These four colours appear only in the price-composition bars and their
  legends, each shown as a small square swatch beside the part's name, never as a coloured edge.
  ISP and VAT were darkened from #e07b00 and #2a78d6 so white labels on them reach 4.5:1; an
  unselected part is a light tint of its colour with Ink text, never faded by opacity.

### Map and charts
- **Map Ground** (#e6f1ea) under the tiles while they load.
- **Meter** (#6fcf97) for the district and trip bars; **Best Ring** (#ffc65c) marks the one best
  station on a map; **Amber Edge** (#e3ae4f) and **Alarm Edge** (#e7a39d) outline dearer and
  suspicious price pins and the matching legend dots.
- **You Are Here** (#1769e0): only the dot for the searched place, the map convention for "you".
- **Neutral Wash** (#f3f6f4) for tags and the strip when the news has no direction.
- Every colour lives once, as a variable in `:root`; rules use the variables, never a literal.

### Named Rules
**The One Green Rule.** Pump Green is the only action colour. Never add a second accent for buttons,
links or selection.

**The Meaning Rule.** Green means cheaper or go, amber means dearer or fill up first, red means
something is wrong. Never use these colours decoratively.

## Typography

**Font:** Overpass (variable, 100 to 900) with system-ui as fallback. A local copy whose vertical
metrics were adjusted so capitals sit centred in buttons and labels. Numbers are always tabular.

### Hierarchy
- **Display** (800, clamp 27 to 40px, 1.1, -0.025em): one page title per screen; balanced wrapping.
- **Headline** (800, 24px, 1.25, -0.02em): the answer and section titles.
- **Title** (750, 20px, 1.25, -0.01em): subsections and card groups.
- **Figure** (800, 25px, 1.15, -0.02em, tabular): prices and key numbers. Station prices in cards
  use 23px; the price in a map popup 26px.
- **Body** (400, 17px, 1.45, tabular): all reading text; paragraphs stop around 62 to 68
  characters.
- **Label** (650, 15px): form labels, chips, buttons (buttons at 750).
- **Meta** (400, 15px, Ink Soft): sources, update times, notes. Never smaller than 13px.
- **Small** (400, 14px): second lines in lists, figure captions, tags, table labels.
- **Caption** (600, 13px): bottom tab labels and the index's "N partes". The floor for text.
- **Pin** (600, 12px): words inside map pins ("média", "N postos") only; the price in a pin stays
  at 15px or more.

### Named Rules
**The Loud Numbers Rule.** The price is always the heaviest thing in its group. Text around it stays
regular weight and Ink Soft.

## Layout

Mobile first. Phones (below 700px) get a bottom tab bar of six equal tabs (55px tall, plus the safe
area) and 16px page padding. From 700px, two-column forms and grids; from 900px, the header sticks
at the top (64px) and the map home becomes a 420px list beside a full-height sticky map. Content
pages are capped at 1180px with 24px padding; the map home is full width.

Spacing follows a small set of steps: 6, 8, 12, 16, 24 and 32px. Sections on long pages are
separated by 44px, a hairline rule and a green "Parte N de M" label. Breakpoints in use: 360, 370,
420, 700 and 900px.

## Elevation & Depth

Mostly flat. Hierarchy comes from mint and white blocks and hairline borders. One shadow exists, for
elements that float above the page.

**Shadow Vocabulary**
- **Lift** (`0 2px 6px rgb(16 80 48 / .08), 0 10px 30px rgb(16 80 48 / .08)`): forms on planning
  screens, dropdown lists, map popups, map controls, the map legend, the simulator and the selected
  price-part card.
- Map price labels use a tighter shadow of their own, and a 3px ring (Leaf at 35 %, or amber for
  the cheapest) on hover and highlight.

### Named Rules
**The Float Only Rule.** Only things that float above the page, or that are selected, get the Lift
shadow. Static content cards stay flat with a hairline border.

## Shapes

Friendly, rounded and consistent. Pills (99px) for every choice: chips, tabs, tags, the page index.
Content panels and cards are 18px; notices and expandable boxes 14px; inputs and buttons 12px; logo
tiles and small price labels 9 to 11px. Borders are 1px Hairline on content, 1.5px Field Edge on
inputs and 1.5px Chip Edge on unselected chips. Bars in charts are rounded at both ends (6px; 12px on
the outer ends of the price bar) with 2px white gaps between segments.

## Components

### Buttons
Direct and solid. **Primary**: Pump Green, white 750 text, 12px radius, 50px tall (44px small),
22px side padding; hover Pump Green Pressed; disabled at 60 % opacity. **Secondary**: white with a
1.5px Field Edge border. **Link button**: green 700 text, no box, underline on hover.

### Chips
The main way to choose. White pills with a 1.5px Chip Edge border, 650 weight, 44px tall; hover Mint;
selected Pump Green with white text (`aria-pressed`). The fuel picker lays them out as an even grid
of three, with a pill-shaped select for other fuels.

### Inputs
White, 50px tall, 12px radius, 1.5px Field Edge border, placeholder #6b857a. Address search shows a
floating list with the Lift shadow; the highlighted option is Mint Deep.

### Navigation
Pill tabs with an icon: Ink Soft text, hover Mint, current tab Mint Deep with Forest text. On phones
they become a fixed bottom bar with the icon above the label.

### The Answer (signature component)
The first thing on every screen: a Mint panel, 18px radius, 20px padding, with a green kicker line,
a Headline answer, and figures in Figure type (the first or "hit" figure in Pump Green), followed by
a Meta line naming the source and time.

### Cards and rows
Station cards are white with a hairline border and 18px radius; the price sits top right in Figure
type. List rows are 58px minimum, with a price label tinted by range (green, white with green border,
amber wash) and Mint on hover.

### Notices and tags
Notices: 14px radius, Mint for information, Caution Wash for warnings, Alarm Wash for errors. Tags:
small pills (14px, 650), neutral, warning, error or solid green for good news.

### The next-week strip
A full-width band under the header on every screen, collapsed to one line: a round 32px mark with an
arrow, a bold headline and one line of advice, and "Porquê" to open the reasons and article links.
Mint and green when prices should go down, Amber Wash and amber when they should go up, neutral grey
when there is no news or the news disagrees.

## Do's and Don'ts

### Do:
- **Do** open every screen with the Answer panel, then the details.
- **Do** show "Fonte" and the update time next to every price, in Meta type.
- **Do** keep all touch targets at least 44px tall.
- **Do** use Pump Green (#0b8043) as the only action and selection colour.
- **Do** keep a 3px Leaf (#18a558) focus ring with a 2px offset on everything focusable.
- **Do** respect reduced motion; keep transitions short (0.15 to 0.2s) and only on state changes.

### Don't:
- **Don't** make it look like a finance dashboard: no dark panels, tickers or walls of charts.
- **Don't** make it look like a government form: no grey, cramped, text-heavy layouts or small type.
- **Don't** make it look like a generic SaaS template: no gradients, glass effects, stock
  illustrations or marketing heroes.
- **Don't** add a dark mode or a second accent colour.
- **Don't** use amber or red decoratively; they mean "dearer" and "something is wrong".
- **Don't** put the Lift shadow on static content cards.
