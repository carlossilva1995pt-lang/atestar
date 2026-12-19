# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Drivers in mainland Portugal deciding where and when to fill up. Usually on a phone, often just
before or during a trip, wanting a quick answer rather than a dashboard. They pick a fuel (gasóleo,
gasolina 95, gasolina 98, GPL and others), a place or a route, and want the cheapest station they can
reasonably reach, with a price they can trust.

Secondary: people reviewing Atestar as a portfolio piece. They see it as a real public product, not
a demo; nothing is designed for them separately.

## Product Purpose

A free public site that answers "where is fuel cheapest for me right now?" in mainland Portugal,
using DGEG's open price data, and helps people understand why prices change and whether to fill up
now or wait.

Success in the coming months: a public launch (DGEG permission and logo rights sorted) with real
drivers using it.

## Positioning

- Every price is DGEG's own figure with DGEG's update time, collected every hour and never altered or
  smoothed.
- Answer-first: each screen leads with the answer (the cheapest station near you, on your route, the
  direction of next Monday's change), then the detail.
- It explains the price, not just lists it: the Preço tab breaks a litre into product and margins,
  ISP, carbon tax and VAT from the official rates in force, read automatically from the Diário da
  República.
- Next week's direction (up, down or about the same) comes from what several Portuguese publishers
  report, with links to the original articles; never a figure, never invented.

## Operating Context

- Screens (six tabs): Mapa (home: the map and the cheapest stations near you), Viagem (cheapest
  stations along a route), Comparar (regions and brands), Tendências (weekly trends), Preço (what a
  litre is made of, with a "what if" simulator), Ajuda (how it works).
- A strip under the header on every screen says whether prices should go up, go down or stay the
  same next Monday. Most stations change prices on Mondays; forecasts appear in the news on Thursday
  and Friday.
- Data: DGEG prices hourly via GitHub Actions; ISP portarias from the Diário da República Série I
  feed; ECB euro-dollar rate; the news from a fixed list of publishers whose robots.txt allows it.
- Hosted on Render; price history also copied to Supabase.

## Capabilities and Constraints

- Mainland Portugal only: no islands.
- pt-PT throughout, comma decimals, 24-hour time, dates as dd/mm/aaaa.
- Every price shows "Fonte: DGEG" and its update time.
- Price changes are shown in cents per litre and euros per 50-litre tank, never as percentages. The
  one exception is the composition of a litre on the Preço tab (shares of the price).
- No accounts, no chatbot, no queue or busyness data (no open source exists; never estimated), no
  toll prices, no tracking. Store only what is needed to deliver a feature.
- Publishers' content: facts only, with a link to the source; article text is never republished.
- The routing provider sits behind an interface (openrouteservice now, self-hosted OSRM later).
- Plain HTML, CSS and JavaScript with no build step; FastAPI backend.
- Undecided: alerts (RSS first, Telegram optional) come after launch; when the site reads its
  history from Supabase.

## Brand Commitments

- Name: Atestar ("to fill the tank to the top").
- White and green, light only (binding).
- Map is the home page; mobile first.
- Voice: plain, calm European Portuguese; short sentences; say what is known and how fresh it is;
  admit uncertainty ("as notícias não concordam") rather than guess.

## Evidence on Hand

- Live DGEG prices for about 3 000 stations, updated hourly, and DGEG's national average since 2015.
- Official tax sources: ISP portarias (Diário da República), carbon-tax rates (AT), VAT.
- Outlook accuracy: on 66 past fuel-weeks of hand-labelled articles the direction was right 62 times;
  the misses were all changes under 1,2 cents (`pipeline/evaluation/`).
- No testimonials, user numbers or press exist; do not invent them.

## Product Principles

1. The answer comes first, then the explanation.
2. Show the source and the time of every number; never alter official data.
3. Honest uncertainty beats false precision: show direction, not invented figures, and say when
   sources disagree.
4. Money in the units drivers feel: cents per litre and euros per tank.
5. Free, private and simple: no accounts, no tracking, nothing stored that is not needed.

## Accessibility & Inclusion

WCAG 2.2 AA: contrast, keyboard use, screen-reader labels, readable text sizes, reduced motion
respected. Many users are on phones outdoors, so large touch targets and legible text matter.
