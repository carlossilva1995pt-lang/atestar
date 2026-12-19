# Handover: decisions that are not in the code

Written 2026-12-15 so the work can continue from any account or tool.
The README explains how the code works. This file records what was decided, and why.

## Where things are

- Repository: https://github.com/carlossilva1995pt-lang/atestar (public, personal account).
- `v1`: frozen, do not touch. `v2`: where work happens. `main`: changes only when Carlos says so.
  `data`: the published price database, written by GitHub Actions.
- GitHub runs scheduled jobs from `main`. GitHub's own timer never fired, so cron-job.org
  starts `collect.yml` every hour. Its GitHub token exists only in cron-job.org.
- Secrets are in `.env` on the Mac (git-ignored): `ORS_API_KEY`, `OPENAI_API_KEY`.
- Hosting (chosen 16 December 2026): Render for the site, set up in `render.yaml`, then Supabase
  (PostgreSQL) for the price history. The site is live at https://atestar.onrender.com. Accounts and subscriptions come later, not now.
  GitHub Actions keeps collecting. Until Supabase holds the history, the `data` branch is the
  only live copy, with one backup per week under the `backups` release.
- Supabase: `pipeline/mirror.py` copies the history every hour (free plan, 500 MB). The site
  switches to it only after a few days of matching copies, and Carlos decides when. Before customer
  accounts: move to the Pro plan and give the copy its own database user instead of `postgres`.
- Each publish is approved by Carlos, one by one.

## Product rules

- Free public tool for mainland Portugal. pt-PT, comma decimals, 24 h time, mobile first.
- White and green, light only. The map is the home page.
- Every price shows "Fonte: DGEG" and DGEG's update time. Prices are never altered or smoothed.
- Price changes are always in cents per litre and euros per tank. Never percentages.
- No accounts, chatbot, queue data, toll prices or islands. No tracking.
- DGEG: at most one full refresh per hour, 1 second between requests, never from a visitor's request.
- Existing screens must not visibly change, except for the outlook strip under the header, the Tendências tab and the Preço tab (the bottom bar on phones now has six tabs).
- The electric vehicle phase was dropped.
- Ask Carlos before adding paid services, changing the stack or scope, or anything hard to reverse.

## Price screen (O preço), added 19 December 2026

- Carlos asked for a separate, interactive tab explaining what a litre is made of, who controls each part and what moves it. It is the sixth tab, "Preço". The README explains how it works.
- The ISP is read automatically from the Diário da República every hour (Carlos asked for it on 19 December 2026). A portaria the job cannot read safely is not used: a GitHub issue says why, and it can be added by hand to `backend/taxes.json`.
- **Once a year, by hand:** the carbon rate in `backend/taxes.json`, published by the AT by 30 November.
- Shares of the price are shown as percentages because Carlos asked for that. Every change stays in cents per litre and euros per tank.

## Phase in progress: outlook, ticker, alerts, trends

Order: trends (done) → outlook back end → ticker and card → alerts → Como funciona and docs.
**Changed 19 December 2026 (Carlos):** the site always shows a simple indicator under the header:
prices should go up ("abasteça antes de segunda-feira"), go down ("espere por segunda-feira") or stay
the same, from what the news says. No figure is shown; it is informative, not a precise prediction.
Before Thursday it says there is no news yet, and when the news disagrees it says so. The trial-week
condition no longer applies to this indicator. The figures and the review issue continue as before.

### Weekly outlook ("Abastecer hoje ou esperar?")

- Runs from Thursday 12:00 to Sunday, every 2–3 hours. Finds articles in feeds and news sitemaps,
  keeps the last 4 days, and opens a page only if its headline looks like a fuel forecast.
- Article text is never stored or republished. Only the facts, headline, publisher, date and link.
- An AI model extracts the facts as JSON. Code then validates them: a change is at most 20 cents,
  the date is the coming Monday, and the fuel is known. "Meio cêntimo" is 0.5. Ranges keep both ends.
- **Provider: OpenAI** (Carlos's choice, 2026-12-15; the brief said Claude Haiku 5.5, same price).
  Start with `gpt-6-luna`, about $0.10 a month. Keep the provider easy to swap.
- **Publishing rule:** at least two independent publishers agree on the direction, within 0.5 cents.
  Then the median is published. Otherwise Carlos reviews it in a GitHub issue that only he can approve.
  Built in `pipeline/consensus.py`, with three additions: the agreeing publishers must be more than half
  of those giving a figure; Diário de Notícias and Dinheiro Vivo count as one; and an agreed figure is
  held for review once any publisher has a different one with the tax change counted. On 14 December
  2026, -8 was agreed but -5 was right (DGEG's average fell 5.3).
- Many publishers repeat one original estimate (ACP, Anarec), so the original source is stored and shown.
- The government often changes the fuel tax (ISP) on Friday evening. Friday's figure is marked
  "antes do acerto do ISP"; the final outlook and alert go out on Saturday morning.
- The real change is measured from our own data: Monday's figure is "provisório", confirmed Tuesday.
- **Accuracy test:** at least 30 hand-labelled articles plus look-alikes, at least 90% right on direction
  and on value. Run it again whenever the prompt or model changes.

  Labels: `pipeline/evaluation/articles.json` (76 articles, March–December 2026: 59 forecasts and
  17 look-alikes). `python evaluation/check.py` confirms every labelled figure is in its article.
- What labelling showed (2026-12-15), to build into the rules:
  - One article often gives two or three estimates, so each is stored with its source.
  - Forecasts before and after the ISP decision are different numbers. Compare like with like.
  - "Marca branca" estimates are for low-cost stations, not the average. Keep them out of the consensus.
  - The week of 9 March was forecast at +23 cents. Carlos decided (2026-12-15): changes above
    20 cents go to review, they are not rejected. Above 60 is treated as an error.
- Reader: `pipeline/extract.py` (prompt, OpenAI call, rules). A figure that is not written in the
  article is never accepted. Accuracy test: `pipeline/evaluation/run.py`.
  First result (2026-12-15, gpt-6-luna): direction 98%, value 96%. See `pipeline/evaluation/RESULTS.md`.
- A third of the articles (the "check" part) must not be used to improve the prompt.

- Weekly job: `pipeline/outlook.py`, run by the hourly `collect.yml`. It needs the GitHub secret
  `OPENAI_API_KEY`. It opens one issue each Friday at 18:00, even when the publishers agree, so Carlos
  can follow the trial week. The site does not read its tables yet (`SITE_DROPS` in `publish.py`).
- Checked against past weeks with DGEG's national average: when publishers agreed (13 cases) the
  direction was always right, but the size was off by about 1.5 cents on average, and 4.3 at most.

### News sources

| Use | Why |
|---|---|
| ECO, Executive Digest, RTP, Observador, Diário de Notícias / Dinheiro Vivo, Jornal Económico, SAPO 24, Postal, Razão Automóvel | robots.txt allows us and does not block AI (checked 2026-12-15) |

| Do not use | Why |
|---|---|
| CNN Portugal, TVI, Jornal de Negócios | robots.txt blocks OpenAI by name |
| Expresso, SIC Notícias, Notícias ao Minuto, Público, Jornal de Notícias, ZAP | robots.txt blocks AI crawlers |
| Google News | robots.txt disallows its search feed |
| Renascença | refuses our requests |

### Alerts

- RSS and an optional Telegram channel first. Browser notifications wait for hosting and a private
  database, because subscriptions cannot be kept in a public repository.
- At most about two notifications a week. Store only what is needed to deliver them.

## Before launch

- Email DGEG and check rights to the brand logos. The openrouteservice key stays the same (Carlos's
  choice); its free plan does not allow commercial use.
- Refresh the address list once or twice a year (README, Addresses).
- Missing logos: Freitas, Nova, BXpress.
- Check DGEG's time zone after the clocks change on 28 March 2027.
- Our own price history starts on 15 December 2026. The first full-week comparison is 4 January 2027.
