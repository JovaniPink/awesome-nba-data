# Awesome NBA Data & Stats [![Awesome](https://awesome.re/badge.svg)](https://awesome.re)

> A curated list of up-to-date NBA data sources, analytics sites, APIs, tools, and explainers. Each item includes a short description and a reliable URL.

Maintained by [Jovani Pink](https://github.com/JovaniPink), with support from The Measured
Studios and community contributors. This public catalog helps people discover useful
sources for NBA data and analysis and understand their limitations. Everyone is welcome to
[suggest a source, report a correction, or contribute](#contributing); no coding is
required to open an issue. See [reuse and attribution](LICENSING.md).

Catalog structure reviewed: August 2026.

Catalog entries present on August 13, 2026, were reviewed on that date. Later additions carry
their own `reviewed_at` dates in the dated [source audit](docs/source-audit.tsv), which records URL
behavior and access classification. The [source matrix](docs/source-matrix.md) keeps programmatic
coverage and use constraints separate from link availability. A responding URL is not permission
to collect, store, model, or republish its data.

The [machine-readable resource index](catalog/resources.v1.json) assigns stable public identifiers while preserving the catalog boundary: inclusion is curation, not endorsement, permission, maintenance proof, or model fitness proof. The index uses schema version 1.1 and retains unknown access and source authority until reviewed evidence is supplied. See the [resource index contract](docs/knowledge-resource-index.md) before using an entry in a model or lab.

## Contents

- [Official & League Data](#official--league-data)
- [Analytics & Advanced Metrics Sites](#analytics--advanced-metrics-sites)
- [APIs & Open Data](#apis--open-data)
- [Licensed Production Feeds](#licensed-production-feeds)
- [YouTube & Learning](#youtube--learning)
- [Data Analysis Libraries & Tools](#data-analysis-libraries--tools)
- [Advanced Stats Explained](#advanced-stats-explained)
- [Legacy / Archived (still useful)](#legacy--archived-still-useful)

---

## Official & League Data

About this section: Official league-operated sites. Best sources for box scores, play-by-play, tracking summaries, rules/officiating and press releases.

- [NBA.com](https://www.nba.com/) - Official league site for scores, schedules, standings, news, and video; use remains subject to NBA terms.
- [NBA Stats (stats.nba.com)](https://www.nba.com/stats/) - Official stats portal for box scores, play-by-play, shooting, tracking summaries, lineups, and Hustle data; it is not a published bulk-data license.
- [NBA Official (Officiating Hub)](https://official.nba.com/) - Official rulebook, Coach's Challenge, and Last Two Minute report hub.
- [NBA Communications](https://pr.nba.com/) - Official press releases for transactions, awards, schedule changes, and league announcements.
- [NBA Injury Report: 2026-27 Season](https://official.nba.com/nba-injury-report-2026-27-season/) - Official, season-specific reports containing participation statuses and stated reasons that teams update throughout reporting windows; this changing web reference is not a historical bulk-data API.
- [NBA Player Transactions](https://www.nba.com/players/transactions) - Official filterable transaction reference for signings, waivers, trades, and other roster moves; the public page does not establish a documented bulk-data license.

## Analytics & Advanced Metrics Sites

High-signal analytics destinations and dashboards (some paid). Great for impact metrics, lineup analysis, and specialty views.

- [Basketball-Reference](https://www.basketball-reference.com/) - Unofficial historical reference for player, team, season, and game pages; automated reuse is governed by Sports Reference's data-use policy.
- [Stathead (Sports-Reference)](https://stathead.com/basketball/) - Paid research queries for player, team, game, streak, and split analysis.
- [ESPN NBA Stats](https://www.espn.com/nba/stats) - Unofficial league-wide player and team leaderboards with sortable tables.
- [Cleaning the Glass](https://cleaningtheglass.com/) - Paid analytics that filter garbage time and provide team, player, and lineup views.
- [Dunks & Threes - EPM](https://dunksandthrees.com/epm) - Derived Estimated Plus-Minus and team-rating leaderboards with a public methodology page.
- [BBall Index - LEBRON](https://www.bball-index.com/lebron-database/) - Derived role, skill, and LEBRON tooling with a mix of public and paid access.
- [PBP Stats](https://www.pbpstats.com/) - Derived on-off, WOWY, lineup, and possession views with a subscriber API.
- [NBAstuffer](https://www.nbastuffer.com/) - Aggregated dashboards, pace/strength-of-schedule, lineup tools, and analytics guides.
- [Keel Stats](https://keelstats.com/nba/leaders) - NBA statistical views alongside Keel's modeled ratings and projections; public pages are free, documented MCP access includes limited account-free coverage, a free account expands historical access, and some tools require Pro. Credited editorial quotation of its own charts and numbers is permitted; bulk extraction and raw redistribution are restricted, and MCP behavior has not been independently tested here.
- [StatsNext NBA defense vs position](https://statsnext.com/nba/defense-vs-position) - Public tables of observed box-score allowances to guards, forwards and centers per game and per 100 possessions, with sample dates and counts; dual-position players are excluded from position tables, results are not opponent-adjusted, and small samples limit interpretation. Free reading does not grant API, bulk-download or redistribution rights.
- [Steezanomics NBA defense vs position](https://steezanomics.com/lab/nba/defense-vs-position/) - Public tables of box-score allowances to PG, SG, SF, PF and C per game, with games counted, through-dates, season and last-10/20/30 views; each game counts a player at his position on his club's ESPN depth chart for that game's date (the first chart on file for earlier games; his current position where no chart lists him), G/F-only players and players absent from current rosters count under All only, so historical position coverage is incomplete, and averages exclude games without a player at the position. The page also shows upcoming player-prop lines. Web reference only: credited quotation of published figures is permitted, with no API, download, bulk-extraction or redistribution grant.
- [RIM (Roster Impact Model)](https://www.revenantresearch.com/rim/) - Free public NBA season forecast and game tracker: daily projected wins, playoff odds and game win chances modeled from multi-season player impact ratings and the injury report, public grading of each forecast, and play-by-play views of every game against the model's pregame projection; model code and data are not open, forecasts dated before November 22, 2026 were rebuilt after the games without injury reports, and accuracy has not been independently audited.
- [Inpredictable](https://www.inpredictable.com/) - Win probability models and tempo/variance research for NBA and other sports.
- [Clutch forecast evaluation](https://clutchledger.com/accuracy/) - Public NBA forecast grading and calibration with separately labeled backtests and linked hash receipts; probabilities blend a model with market prices, app features include paid tiers, and only Clutch's own numbers carry its stated CC BY 4.0 grant. Full-history timing and forecast performance have not been independently audited.
- [BET Intelligence: How accurate are betting odds?](https://betintell.com/are-betting-odds-accurate/) - Public calibration record of de-vigged sportsbook consensus prices saved before each game since 2026-11-17, graded against final results, with an NBA table of 156 games so far (small sample, intervals shown) and a free CC BY 4.0 CSV of aggregated bands; market data analysis, not picks, and the record has not been independently audited.
- [Thinking Basketball (formerly Back Picks)](https://thinkingbasketball.net/) - Ben Taylor's basketball analysis, historical series, and statistical tools; access is mixed, with some articles requiring Patreon membership.
- [82Games](https://www.82games.com/) - Lineup, five-player-unit, on/off, physicality, and game-analysis archives with current-season research.
- [Crafted NBA](https://craftednba.com/) - Player/team dashboards and meta-metrics (DARKO, DRIP, LEBRON, RAPTOR, CraftedPM), comparisons, and roles.
- [NBA RAPM (nbarapm.com)](https://www.nbarapm.com/) - Career and rolling **RAPM** plus cross-metric peak summaries.
- [Ultimate Big Board - NBA draft rankings](https://ultimatebigboard.com/nba/2027/methodology/) - Unofficial aggregate mock-draft rankings with explained methodology, a changing live CSV and fixed dated captures; these represent analyst opinions, not observed performance or draft outcomes, and access grants no blanket upstream reuse rights.

## APIs & Open Data

Programmatic discovery and research tools. An open client or reachable endpoint does not grant
rights to the upstream data.

- [nba_api](https://github.com/swar/nba_api) - Unofficial MIT-licensed Python client for NBA.com endpoints; upstream schemas and endpoints change without a public stability contract.
- [hoopR](https://hoopr.sportsdataverse.org/) - Open-source R package and bulk loaders for men's basketball data, including NBA play-by-play releases from 2002 onward.
- [sportsdataverse-py](https://py.sportsdataverse.org/) - Open-source Python package for NBA schedules, play-by-play, box scores, rosters, and related source wrappers.
- [pbpstats](https://github.com/dblackrun/pbpstats) - Open-source parser that derives possessions, lineups, and shot-zone context from NBA, WNBA, and G League play-by-play.
- [PBP Stats API Docs](https://api.pbpstats.com/docs) - Paid API documentation for derived possession, lineup, on-off, and WOWY data.
- [BALLDONTLIE NBA API](https://docs.balldontlie.io/) - API-key service with free teams, players, and games; statistics, play-by-play, lineups, injuries, and odds require paid tiers.
- [Realtime Sports API - NBA](https://www.realtimesportsapi.com/apis/nba) - Commercial API-key service for NBA scores, play-by-play, box scores, rosters, injuries, and news, aggregated from public sources rather than an official league feed and typically 20-30 seconds behind live with no SLA; the free tier allows 125 calls per month, webhooks require a paid plan, and redistribution requires authorization under the service terms.
- [DunkAPI](https://dunkapi.com/docs) - Commercial API-key service (REST and MCP) for NBA, WNBA and NCAA Division I games, box scores, play-by-play with located shots from 2003-04, team statistics filtered to games before a selected date, injuries and sportsbook lines; a free tier of 500 credits a month, paid plans above it, and terms that allow storing and modeling the data but bar redistributing it as a dataset, feed or API.
- [Sports Odds API (Apify)](https://apify.com/publicrecords/sports-odds-api) - Unofficial paid Apify Actor for point-in-time NBA sportsbook prices from public Kambi feeds; operator coverage varies, and full-board mode is limited to 12 operators per run. Requires an Apify account; historical analysis needs saved retrieval timestamps, each provider's terms apply, and authenticated output accuracy has not been independently qualified.
- [Bet Better NBA model outputs](https://betbetter.world/predicted-scores/nba) - Provides free, keyless CSV and JSON of modeled NBA scores, margins and totals under the publisher's CC BY 4.0 attribution statement; fields can be null, updates are not a historical archive, and forecast accuracy and upstream data rights have not been independently qualified.
- [Hoops Nightly NBA analytics open data](https://github.com/nightlydata-official/nba-analytics-open-data) - Weekly CSV tables of derived NBA analytics (player on-off splits, estimated injury impact, defense against each position, rest-and-travel effects, season simulations, margin distributions, milestones) with a `datapackage.json` data dictionary; CC BY 4.0, mirrored on Hugging Face and Kaggle and archived monthly on Zenodo with a DOI; values are model outputs and aggregates from the publisher, not official NBA statistics, and each weekly refresh replaces the previous tables rather than keeping point-in-time snapshots in the repository.
- [Kaggle - NBA Datasets](https://www.kaggle.com/search?q=NBA+dataset) - Community dataset index where provenance, license, coverage, and correction behavior must be checked per dataset.

## Licensed Production Feeds

Commercial feeds whose contract, purchased products, and approved purpose determine permitted use.

- [Sportradar NBA API](https://developer.sportradar.com/basketball/docs/nba-ig-api-basics) - Licensed B2B NBA feeds with schedules, rosters, statistics, play-by-play, change logs, and provider identifiers.
- [SportsDataIO NBA API](https://sportsdata.io/developers/api-documentation/nba) - Commercial NBA feeds for scores, statistics, play-by-play, injuries, projections, and betting data with subscription-specific access.

## YouTube & Learning

- [Thinking Basketball](https://www.youtube.com/ThinkingBasketball) - Film + stats breakdowns, metric explainers, historical series.
- [The Athletic (NBA)](https://www.youtube.com/channel/UCCl9GMgbh3IbMwyMcU3YLjA) - Reporting and analysis.
- [Hoops Tonight](https://www.youtube.com/channel/UCw8h_jH2gB20wcZTJiaQNCA) - Analytics, history, and film breakdowns.

## Data Analysis Libraries & Tools

- [Polars](https://pola.rs/) - Open-source DataFrame engine suited to typed, lazy transformations over Parquet and other analytical formats.
- [DuckDB](https://duckdb.org/) - Open-source analytical database for local SQL over Parquet and reproducible research snapshots.
- [Basketball Reference Web Scraper](https://github.com/jaebradley/basketball_reference_web_scraper) - Unofficial Python scraper retained for legacy research; Sports Reference policy review is required before automated use.

## Advanced Stats Explained

- [PER - Player Efficiency Rating](https://en.wikipedia.org/wiki/Player_efficiency_rating) - Overview of John Hollinger's pace-adjusted box-score summary metric.
- [Win Shares](https://www.basketball-reference.com/about/ws.html) - Basketball-Reference methodology for allocating estimated team wins to players.
- [VORP - Value Over Replacement Player](https://en.wikipedia.org/wiki/Value_over_replacement_player) - Overview of the box-score estimate of points contributed relative to a replacement player.
- [BPM - Box Plus/Minus](https://www.basketball-reference.com/about/bpm2.html) - Basketball-Reference methodology for estimating player contribution per 100 possessions from box-score data.
- [TS% - True Shooting Percentage](https://en.wikipedia.org/wiki/True_shooting_percentage) - Overview of scoring efficiency that incorporates field goals, three-pointers, and free throws.
- [eFG% - Effective Field Goal Percentage](https://www.breakthroughbasketball.com/stats/effective-field-goal-percentage) - Explanation of field-goal percentage adjusted for the added value of three-pointers.
- [Net Rating](https://www.bball-index.com/is-net-rating-still-king/) - Discussion of team or lineup point differential per 100 possessions and its limitations.
- [EPM - Estimated Plus-Minus Methodology](https://dunksandthrees.com/about/epm) - Dunks & Threes methodology for its player-impact estimate.
- [LEBRON - Metric Introduction](https://www.bball-index.com/lebron-introduction/) - Basketball Index introduction to its player-impact metric and design goals.

## Legacy / Archived (still useful)

Historical or lower-activity resources - good references, but not always current.

- [FiveThirtyEight Historical RAPTOR Data](https://github.com/fivethirtyeight/data/tree/master/nba-raptor) - Archived player-impact estimates and CSV field documentation; historical coverage uses different model inputs across eras, including box-score estimates before modern tracking data, and is not a current-season feed or a substitute for the unavailable original methodology article.

---

## Contributing

Help make this catalog more useful: suggest a source, report a broken link, improve a
limitation, or clarify an explanation. First-time contributors are welcome, and opening
an issue does not require coding. Start with the [contribution guide](contributing.md).
We review evidence and disclose affiliations; inclusion is not endorsement or a grant
of rights to third-party data. Please follow our [Code of Conduct](code-of-conduct.md).
