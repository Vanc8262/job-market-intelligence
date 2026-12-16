# Census cohort 2026-12-panel: board check

**Status:** approved by Van and enabled in `config/extractors.yaml` on 2026-12-16, after the 50-board dry run (collect run #72: 47 min, 1 of 72 targets failed, +9,665 Bronze files, jmip-data pack 136 to 246 MiB).

Candidate boards for the first census cohort (design `docs/design/2026-11-28-market-refocus-design.md`, "Employers and cohorts"), each dry-run with `scripts/check_board.py` through `scripts/check_boards.py` in the `check-boards` workflow, run [49556897636](https://github.com/Vanc8262/job-market-intelligence/actions/runs/49556897636) on 2026-12-15. Counts are from that one run and move daily.

A board passes `check_board.py` when it answers, lists postings and has at least one US posting. Two more rules decide which passing boards are proposed:

- **At least one US technical posting** (`us_technical_posting_count`, US postings in a `technical_families` family): the cohort is for US technical hiring.
- **At most 2000 postings** (`per_target_limit.census`): a bigger board is capped, which breaks the census denominator.

## Summary

| | Boards | Postings | US postings | US technical |
| --- | --- | --- | --- | --- |
| Proposed | 170 | 24553 | 16206 | 6295 |
| Passed, left out | 19 | 6859 | 6104 | 3021 |
| Failed | 44 | 16 | 0 | 0 |

### Proposed by industry

| Industry | Boards | US technical postings |
| --- | --- | --- |
| software | 48 | 2033 |
| fintech | 18 | 562 |
| healthcare | 14 | 401 |
| security | 13 | 254 |
| retail_ecommerce | 11 | 212 |
| transportation_logistics | 10 | 774 |
| consumer | 9 | 174 |
| manufacturing_industrial | 9 | 1038 |
| financial_services | 8 | 262 |
| media_entertainment | 7 | 280 |
| biotech_pharma | 6 | 91 |
| education | 4 | 39 |
| government_nonprofit | 4 | 26 |
| real_estate_construction | 4 | 78 |
| energy_utilities | 3 | 22 |
| telecom | 2 | 49 |

### Proposed by size band (employees)

| Size band (employees) | Boards | US technical postings |
| --- | --- | --- |
| 1k-10k | 85 | 4661 |
| 200-1k | 65 | 1389 |
| <200 | 16 | 92 |
| 10k+ | 4 | 153 |

### Proposed by source

| Source | Boards | US technical postings |
| --- | --- | --- |
| greenhouse | 113 | 4253 |
| ashby | 44 | 1605 |
| lever | 13 | 437 |

## Known limits

- **Not a balanced stratified sample.** Greenhouse, Lever and Ashby boards lean to software and
  mid-size companies: 48 of 170 are software, 4 are 10k+ (two of them mostly non-US), and none
  is consulting_services. Industry and size estimates for thin strata will have wide intervals.
- **Defense and aerospace gap.** SpaceX and Anduril (about 3,000 US technical postings between
  them) are left out because they list more than the census cap. Raising the cap for them is a
  later choice, not part of this cohort.
- **The technical rule is a one-day, taxonomy-dependent snapshot** and only removes boards with
  zero US technical postings. Dropbox (6 US, 0 technical) and Braze (13 US, 0 technical) may be
  country or family detection gaps rather than real absence; they stay out of this cohort.
- **Volume is above the design's estimate.** The design assumed 10,000 to 20,000 postings for
  about 300 boards; these 170 list about 24,500 (about 144 per board). The 50-board dry run
  should be picked to match this posting distribution, including at least one board above 800
  postings (Carvana, Veeva, OpenAI), and run time extrapolated by postings, not boards. Record
  a second-day run as well, since day one writes every posting to Bronze.
- **Counts move daily.** A few boards will empty or fail between this check and enabling;
  `board_health` disables dead boards and the failure gate is per operation.

## Proposed boards

| Target | Company | Source | Token | Industry | Size | Postings | US | US technical |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| airbnb-greenhouse | Airbnb | greenhouse | airbnb | consumer | 1k-10k | 176 | 83 | 50 |
| stripe-greenhouse | Stripe | greenhouse | stripe | fintech | 1k-10k | 736 | 356 | 132 |
| databricks-greenhouse | Databricks | greenhouse | databricks | software | 1k-10k | 791 | 126 | 27 |
| gitlab-greenhouse | GitLab | greenhouse | gitlab | software | 1k-10k | 232 | 104 | 40 |
| elastic-greenhouse | Elastic | greenhouse | elastic | software | 1k-10k | 313 | 93 | 36 |
| mongodb-greenhouse | MongoDB | greenhouse | mongodb | software | 1k-10k | 448 | 170 | 68 |
| twilio-greenhouse | Twilio | greenhouse | twilio | telecom | 1k-10k | 103 | 43 | 29 |
| okta-greenhouse | Okta | greenhouse | okta | security | 1k-10k | 341 | 106 | 47 |
| figma-greenhouse | Figma | greenhouse | figma | software | 1k-10k | 153 | 100 | 46 |
| asana-greenhouse | Asana | greenhouse | asana | software | 1k-10k | 117 | 21 | 5 |
| pinterest-greenhouse | Pinterest | greenhouse | pinterest | media_entertainment | 1k-10k | 139 | 107 | 80 |
| reddit-greenhouse | Reddit | greenhouse | reddit | media_entertainment | 1k-10k | 179 | 141 | 94 |
| discord-greenhouse | Discord | greenhouse | discord | consumer | 200-1k | 27 | 26 | 12 |
| robinhood-greenhouse | Robinhood | greenhouse | robinhood | fintech | 1k-10k | 187 | 150 | 57 |
| coinbase-greenhouse | Coinbase | greenhouse | coinbase | fintech | 1k-10k | 229 | 174 | 103 |
| affirm-greenhouse | Affirm | greenhouse | affirm | fintech | 1k-10k | 218 | 100 | 55 |
| brex-greenhouse | Brex | greenhouse | brex | fintech | 1k-10k | 280 | 232 | 65 |
| gusto-greenhouse | Gusto | greenhouse | gusto | software | 1k-10k | 85 | 79 | 39 |
| samsara-greenhouse | Samsara | greenhouse | samsara | transportation_logistics | 1k-10k | 315 | 156 | 28 |
| lyft-greenhouse | Lyft | greenhouse | lyft | transportation_logistics | 1k-10k | 148 | 77 | 33 |
| instacart-greenhouse | Instacart | greenhouse | instacart | retail_ecommerce | 1k-10k | 103 | 60 | 22 |
| doordash-greenhouse | DoorDash | greenhouse | doordashusa | retail_ecommerce | 10k+ | 396 | 354 | 101 |
| duolingo-greenhouse | Duolingo | greenhouse | duolingo | education | 200-1k | 61 | 50 | 24 |
| coursera-greenhouse | Coursera | greenhouse | coursera | education | 1k-10k | 39 | 9 | 1 |
| sofi-greenhouse | SoFi | greenhouse | sofi | fintech | 1k-10k | 62 | 23 | 4 |
| toast-greenhouse | Toast | greenhouse | toast | software | 1k-10k | 254 | 187 | 30 |
| vercel-greenhouse | Vercel | greenhouse | vercel | software | 200-1k | 76 | 58 | 27 |
| cockroach-labs-greenhouse | Cockroach Labs | greenhouse | cockroachlabs | software | 200-1k | 7 | 6 | 2 |
| pagerduty-greenhouse | PagerDuty | greenhouse | pagerduty | software | 1k-10k | 52 | 38 | 6 |
| fivetran-greenhouse | Fivetran | greenhouse | fivetran | software | 1k-10k | 170 | 123 | 48 |
| tanium-greenhouse | Tanium | greenhouse | tanium | security | 1k-10k | 69 | 48 | 23 |
| rubrik-greenhouse | Rubrik | greenhouse | rubrik | security | 1k-10k | 230 | 86 | 26 |
| relativity-space-greenhouse | Relativity Space | greenhouse | relativity | manufacturing_industrial | 1k-10k | 390 | 390 | 206 |
| zipline-greenhouse | Zipline | greenhouse | flyzipline | transportation_logistics | 200-1k | 279 | 243 | 116 |
| waymo-greenhouse | Waymo | greenhouse | waymo | transportation_logistics | 1k-10k | 330 | 278 | 181 |
| nuro-greenhouse | Nuro | greenhouse | nuro | transportation_logistics | 200-1k | 92 | 79 | 64 |
| flexport-greenhouse | Flexport | greenhouse | flexport | transportation_logistics | 1k-10k | 226 | 105 | 19 |
| motive-greenhouse | Motive | greenhouse | gomotive | transportation_logistics | 1k-10k | 181 | 86 | 19 |
| project44-greenhouse | project44 | greenhouse | project44 | transportation_logistics | 200-1k | 11 | 5 | 2 |
| oscar-health-greenhouse | Oscar Health | greenhouse | oscar | healthcare | 1k-10k | 165 | 165 | 48 |
| flatiron-health-greenhouse | Flatiron Health | greenhouse | flatironhealth | healthcare | 1k-10k | 15 | 9 | 2 |
| komodo-health-greenhouse | Komodo Health | greenhouse | komodohealth | healthcare | 200-1k | 17 | 11 | 4 |
| zocdoc-greenhouse | Zocdoc | greenhouse | zocdoc | healthcare | 200-1k | 63 | 50 | 16 |
| garner-health-greenhouse | Garner Health | greenhouse | garnerhealth | healthcare | 200-1k | 54 | 31 | 20 |
| omada-health-greenhouse | Omada Health | greenhouse | omadahealth | healthcare | 200-1k | 27 | 27 | 10 |
| ginkgo-bioworks-greenhouse | Ginkgo Bioworks | greenhouse | ginkgobioworks | biotech_pharma | 200-1k | 16 | 16 | 10 |
| generate-biomedicines-greenhouse | Generate Biomedicines | greenhouse | generatebiomedicines | biotech_pharma | 200-1k | 15 | 15 | 4 |
| natera-greenhouse | Natera | greenhouse | natera | biotech_pharma | 1k-10k | 207 | 203 | 38 |
| the-new-york-times-greenhouse | The New York Times | greenhouse | thenewyorktimes | media_entertainment | 1k-10k | 123 | 118 | 25 |
| peloton-greenhouse | Peloton | greenhouse | peloton | consumer | 1k-10k | 50 | 35 | 12 |
| twitch-greenhouse | Twitch | greenhouse | twitch | media_entertainment | 1k-10k | 50 | 50 | 22 |
| roku-greenhouse | Roku | greenhouse | roku | media_entertainment | 1k-10k | 87 | 57 | 44 |
| stitch-fix-greenhouse | Stitch Fix | greenhouse | stitchfix | retail_ecommerce | 1k-10k | 12 | 12 | 5 |
| faire-greenhouse | Faire | greenhouse | faire | retail_ecommerce | 1k-10k | 70 | 51 | 26 |
| rent-the-runway-greenhouse | Rent the Runway | greenhouse | renttherunway | retail_ecommerce | 1k-10k | 23 | 21 | 2 |
| carta-greenhouse | Carta | greenhouse | carta | fintech | 1k-10k | 62 | 30 | 2 |
| gemini-greenhouse | Gemini | greenhouse | gemini | fintech | 200-1k | 5 | 4 | 2 |
| bill-greenhouse | BILL | greenhouse | billcom | fintech | 1k-10k | 43 | 43 | 25 |
| blend-greenhouse | Blend | greenhouse | blend | fintech | 200-1k | 9 | 9 | 5 |
| upstart-greenhouse | Upstart | greenhouse | upstart | fintech | 1k-10k | 67 | 67 | 35 |
| navan-greenhouse | Navan | greenhouse | tripactions | software | 1k-10k | 223 | 127 | 17 |
| checkr-greenhouse | Checkr | greenhouse | checkr | software | 200-1k | 33 | 33 | 6 |
| hudson-river-trading-greenhouse | Hudson River Trading | greenhouse | wehrtyou | financial_services | 200-1k | 83 | 65 | 38 |
| imc-trading-greenhouse | IMC Trading | greenhouse | imc | financial_services | 1k-10k | 140 | 59 | 35 |
| jump-trading-greenhouse | Jump Trading | greenhouse | jumptrading | financial_services | 1k-10k | 63 | 16 | 10 |
| point72-greenhouse | Point72 | greenhouse | point72 | financial_services | 1k-10k | 199 | 87 | 53 |
| clear-street-greenhouse | Clear Street | greenhouse | clearstreet | financial_services | 200-1k | 31 | 22 | 12 |
| drw-greenhouse | DRW | greenhouse | drweng | financial_services | 1k-10k | 147 | 73 | 59 |
| tower-research-capital-greenhouse | Tower Research Capital | greenhouse | towerresearchcapital | financial_services | 1k-10k | 90 | 31 | 25 |
| code-for-america-greenhouse | Code for America | greenhouse | codeforamerica | government_nonprofit | 200-1k | 9 | 9 | 5 |
| nava-pbc-greenhouse | Nava PBC | greenhouse | navapbc | government_nonprofit | 200-1k | 19 | 13 | 8 |
| bandwidth-greenhouse | Bandwidth | greenhouse | bandwidth | telecom | 1k-10k | 40 | 39 | 20 |
| redwood-materials-greenhouse | Redwood Materials | greenhouse | redwoodmaterials | manufacturing_industrial | 1k-10k | 99 | 99 | 40 |
| compass-greenhouse | Compass | greenhouse | urbancompass | real_estate_construction | 1k-10k | 147 | 130 | 54 |
| formlabs-greenhouse | Formlabs | greenhouse | formlabs | manufacturing_industrial | 200-1k | 280 | 208 | 64 |
| vast-greenhouse | Vast Space | greenhouse | vast | manufacturing_industrial | 200-1k | 201 | 198 | 106 |
| anthropic-greenhouse | Anthropic | greenhouse | anthropic | software | 1k-10k | 718 | 555 | 274 |
| scale-ai-greenhouse | Scale AI | greenhouse | scaleai | software | 1k-10k | 165 | 129 | 66 |
| hubspot-greenhouse | HubSpot | greenhouse | hubspotjobs | software | 1k-10k | 39 | 11 | 9 |
| zscaler-greenhouse | Zscaler | greenhouse | zscaler | security | 1k-10k | 350 | 141 | 81 |
| smartsheet-greenhouse | Smartsheet | greenhouse | smartsheet | software | 1k-10k | 78 | 32 | 12 |
| intercom-greenhouse | Intercom | greenhouse | intercom | software | 1k-10k | 154 | 56 | 17 |
| mixpanel-greenhouse | Mixpanel | greenhouse | mixpanel | software | 200-1k | 42 | 27 | 13 |
| launchdarkly-greenhouse | LaunchDarkly | greenhouse | launchdarkly | software | 200-1k | 31 | 15 | 4 |
| grafana-labs-greenhouse | Grafana Labs | greenhouse | grafanalabs | software | 1k-10k | 119 | 45 | 13 |
| honeycomb-greenhouse | Honeycomb | greenhouse | honeycomb | software | <200 | 17 | 10 | 4 |
| starburst-greenhouse | Starburst | greenhouse | starburst | software | 200-1k | 31 | 21 | 11 |
| snorkel-ai-greenhouse | Snorkel AI | greenhouse | snorkelai | software | <200 | 40 | 20 | 8 |
| coreweave-greenhouse | CoreWeave | greenhouse | coreweave | software | 1k-10k | 328 | 302 | 162 |
| nextdoor-greenhouse | Nextdoor | greenhouse | nextdoor | media_entertainment | 200-1k | 26 | 24 | 12 |
| yext-greenhouse | Yext | greenhouse | yext | software | 1k-10k | 33 | 14 | 6 |
| riskified-greenhouse | Riskified | greenhouse | riskified | fintech | 200-1k | 51 | 6 | 1 |
| zoox-lever | Zoox | lever | zoox | transportation_logistics | 1k-10k | 260 | 257 | 176 |
| veeva-systems-lever | Veeva Systems | lever | veeva | healthcare | 1k-10k | 874 | 444 | 156 |
| outreach-lever | Outreach | lever | outreach | software | 1k-10k | 13 | 9 | 4 |
| match-group-lever | Match Group | lever | matchgroup | consumer | 1k-10k | 74 | 45 | 23 |
| wealthfront-lever | Wealthfront | lever | wealthfront | fintech | 200-1k | 14 | 14 | 5 |
| lyra-health-lever | Lyra Health | lever | lyrahealth | healthcare | 1k-10k | 398 | 331 | 12 |
| jumpcloud-lever | JumpCloud | lever | jumpcloud | security | 200-1k | 33 | 5 | 1 |
| anchorage-digital-lever | Anchorage Digital | lever | anchorage | fintech | 200-1k | 10 | 6 | 1 |
| sysdig-lever | Sysdig | lever | sysdig | security | 200-1k | 37 | 19 | 1 |
| ro-lever | Ro | lever | ro | healthcare | 200-1k | 54 | 54 | 21 |
| aledade-lever | Aledade | lever | aledade | healthcare | 1k-10k | 61 | 59 | 19 |
| greenlight-lever | Greenlight | lever | greenlight | fintech | 200-1k | 11 | 8 | 1 |
| openai-ashby | OpenAI | ashby | openai | software | 1k-10k | 907 | 686 | 414 |
| notion-ashby | Notion | ashby | notion | software | 1k-10k | 171 | 90 | 37 |
| linear-ashby | Linear | ashby | linear | software | <200 | 31 | 16 | 6 |
| replit-ashby | Replit | ashby | replit | software | 200-1k | 34 | 29 | 18 |
| supabase-ashby | Supabase | ashby | supabase | software | 200-1k | 82 | 6 | 2 |
| posthog-ashby | PostHog | ashby | posthog | software | <200 | 11 | 5 | 1 |
| perplexity-ashby | Perplexity | ashby | perplexity | software | 200-1k | 147 | 125 | 57 |
| cohere-ashby | Cohere | ashby | cohere | software | 200-1k | 118 | 32 | 10 |
| harvey-ashby | Harvey | ashby | harvey | software | 200-1k | 340 | 235 | 119 |
| vanta-ashby | Vanta | ashby | vanta | security | 200-1k | 48 | 23 | 9 |
| drata-ashby | Drata | ashby | drata | security | 200-1k | 5 | 4 | 1 |
| snowflake-ashby | Snowflake | ashby | snowflake | software | 1k-10k | 402 | 232 | 143 |
| zapier-ashby | Zapier | ashby | zapier | software | 200-1k | 5 | 3 | 1 |
| modern-treasury-ashby | Modern Treasury | ashby | moderntreasury | fintech | <200 | 3 | 3 | 2 |
| hims-hers-ashby | Hims & Hers | ashby | hims-and-hers | healthcare | 1k-10k | 142 | 130 | 29 |
| elevenlabs-ashby | ElevenLabs | ashby | elevenlabs | software | 200-1k | 90 | 16 | 1 |
| runway-ashby | Runway | ashby | runway | media_entertainment | <200 | 3 | 3 | 3 |
| pinecone-ashby | Pinecone | ashby | pinecone | software | <200 | 9 | 9 | 5 |
| hex-ashby | Hex | ashby | hex | software | <200 | 43 | 43 | 21 |
| airbyte-ashby | Airbyte | ashby | airbyte | software | <200 | 12 | 9 | 4 |
| temporal-ashby | Temporal | ashby | temporal | software | 200-1k | 104 | 77 | 44 |
| 1password-ashby | 1Password | ashby | 1password | security | 1k-10k | 61 | 44 | 22 |
| sierra-ashby | Sierra | ashby | sierra | software | 200-1k | 200 | 117 | 43 |
| plaid-ashby | Plaid | ashby | plaid | fintech | 1k-10k | 135 | 128 | 63 |
| kraken-ashby | Kraken | ashby | kraken.com | fintech | 1k-10k | 45 | 18 | 4 |
| socure-ashby | Socure | ashby | socure | security | 200-1k | 69 | 64 | 34 |
| cartesia-ashby | Cartesia | ashby | cartesia | software | <200 | 23 | 20 | 6 |
| writer-ashby | Writer | ashby | writer | software | 200-1k | 49 | 35 | 12 |
| saronic-ashby | Saronic | ashby | saronic | manufacturing_industrial | 200-1k | 318 | 316 | 117 |
| applied-intuition-ashby | Applied Intuition | ashby | applied | transportation_logistics | 1k-10k | 247 | 189 | 136 |
| crusoe-ashby | Crusoe | ashby | crusoe | software | 1k-10k | 258 | 244 | 89 |
| watershed-ashby | Watershed | ashby | watershed | energy_utilities | 200-1k | 44 | 20 | 6 |
| benchling-ashby | Benchling | ashby | benchling | biotech_pharma | 200-1k | 56 | 45 | 17 |
| chai-discovery-ashby | Chai Discovery | ashby | chaidiscovery | biotech_pharma | <200 | 24 | 24 | 12 |
| brightwheel-ashby | Brightwheel | ashby | brightwheel | education | 200-1k | 20 | 14 | 5 |
| persona-ashby | Persona | ashby | persona | security | 200-1k | 9 | 9 | 2 |
| semgrep-ashby | Semgrep | ashby | semgrep | security | <200 | 16 | 12 | 5 |
| material-security-ashby | Material Security | ashby | materialsecurity | security | <200 | 6 | 6 | 2 |
| coupang-greenhouse | Coupang | greenhouse | coupang | retail_ecommerce | 10k+ | 674 | 52 | 37 |
| carvana-greenhouse | Carvana | greenhouse | carvana | retail_ecommerce | 10k+ | 1509 | 1509 | 9 |
| sweetgreen-greenhouse | Sweetgreen | greenhouse | sweetgreen | consumer | 1k-10k | 61 | 61 | 1 |
| harry-s-greenhouse | Harry's | greenhouse | harrys | consumer | 200-1k | 16 | 14 | 1 |
| hellofresh-greenhouse | HelloFresh | greenhouse | hellofresh | retail_ecommerce | 10k+ | 343 | 110 | 6 |
| misfits-market-greenhouse | Misfits Market | greenhouse | misfitsmarket | retail_ecommerce | 1k-10k | 42 | 41 | 1 |
| stockx-greenhouse | StockX | greenhouse | stockx | retail_ecommerce | 1k-10k | 17 | 13 | 2 |
| goat-group-greenhouse | GOAT Group | greenhouse | goatgroup | retail_ecommerce | 1k-10k | 10 | 10 | 1 |
| life360-greenhouse | Life360 | greenhouse | life360 | consumer | 200-1k | 33 | 33 | 17 |
| oura-greenhouse | Oura | greenhouse | oura | consumer | 200-1k | 100 | 88 | 49 |
| eight-sleep-ashby | Eight Sleep | ashby | eightsleep | consumer | 200-1k | 33 | 25 | 9 |
| speak-ashby | Speak | ashby | speak | education | <200 | 30 | 21 | 9 |
| mozilla-greenhouse | Mozilla | greenhouse | mozilla | government_nonprofit | 200-1k | 130 | 19 | 11 |
| chan-zuckerberg-initiative-greenhouse | Chan Zuckerberg Initiative | greenhouse | chanzuckerberginitiative | government_nonprofit | 200-1k | 3 | 3 | 2 |
| fervo-energy-greenhouse | Fervo Energy | greenhouse | fervoenergy | energy_utilities | 200-1k | 61 | 61 | 14 |
| energyhub-greenhouse | EnergyHub | greenhouse | energyhub | energy_utilities | <200 | 9 | 6 | 2 |
| vts-greenhouse | VTS | greenhouse | vts | real_estate_construction | 200-1k | 11 | 10 | 1 |
| eliseai-ashby | EliseAI | ashby | eliseai | real_estate_construction | 200-1k | 119 | 111 | 21 |
| openspace-greenhouse | OpenSpace | greenhouse | openspace | real_estate_construction | <200 | 13 | 6 | 2 |
| astranis-greenhouse | Astranis | greenhouse | astranis | manufacturing_industrial | 200-1k | 159 | 157 | 79 |
| rocket-lab-greenhouse | Rocket Lab | greenhouse | rocketlab | manufacturing_industrial | 1k-10k | 571 | 480 | 282 |
| lucid-motors-greenhouse | Lucid Motors | greenhouse | lucidmotors | manufacturing_industrial | 1k-10k | 596 | 398 | 127 |
| toyota-research-institute-lever | Toyota Research Institute | lever | tri | manufacturing_industrial | 200-1k | 53 | 53 | 17 |
| twist-bioscience-greenhouse | Twist Bioscience | greenhouse | twistbioscience | biotech_pharma | 200-1k | 68 | 62 | 10 |
| hinge-health-ashby | Hinge Health | ashby | hinge-health | healthcare | 1k-10k | 74 | 67 | 32 |
| headway-ashby | Headway | ashby | headway | healthcare | 200-1k | 72 | 72 | 25 |
| abridge-ashby | Abridge | ashby | abridge | healthcare | 200-1k | 33 | 33 | 7 |
| optiver-greenhouse | Optiver | greenhouse | optiverus | financial_services | 1k-10k | 136 | 46 | 30 |

## Passed but left out

| Target | Company | Postings | US | US technical | Why |
| --- | --- | --- | --- | --- | --- |
| dropbox-greenhouse | Dropbox | 80 | 6 | 0 | no US technical postings |
| airtable-greenhouse | Airtable | 11 | 7 | 0 | no US technical postings |
| sumo-logic-greenhouse | Sumo Logic | 26 | 6 | 0 | no US technical postings |
| anduril-greenhouse | Anduril | 2625 | 2499 | 1560 | over the 2000 census cap |
| spacex-greenhouse | SpaceX | 3496 | 3489 | 1461 | over the 2000 census cap |
| freenome-greenhouse | Freenome | 25 | 2 | 0 | no US technical postings |
| vox-media-greenhouse | Vox Media | 23 | 22 | 0 | no US technical postings |
| buzzfeed-greenhouse | BuzzFeed | 6 | 4 | 0 | no US technical postings |
| axios-greenhouse | Axios | 43 | 19 | 0 | no US technical postings |
| glossier-greenhouse | Glossier | 8 | 8 | 0 | no US technical postings |
| calm-greenhouse | Calm | 1 | 1 | 0 | no US technical postings |
| bridgewater-associates-greenhouse | Bridgewater Associates | 16 | 7 | 0 | no US technical postings |
| palmetto-greenhouse | Palmetto | 1 | 1 | 0 | no US technical postings |
| braze-greenhouse | Braze | 398 | 13 | 0 | no US technical postings |
| hive-lever | Hive | 75 | 1 | 0 | no US technical postings |
| outschool-ashby | Outschool | 1 | 1 | 0 | no US technical postings |
| guild-greenhouse | Guild | 3 | 3 | 0 | no US technical postings |
| dialpad-greenhouse | Dialpad | 19 | 13 | 0 | no US technical postings |
| resilience-greenhouse | Resilience | 2 | 2 | 0 | no US technical postings |

## Failed the check

Mostly a wrong or retired board token (the employer uses another ATS or name). These are not retried in this cohort.

| Target | Source | Token | Reason |
| --- | --- | --- | --- |
| grubhub-greenhouse | greenhouse | grubhub | board did not answer |
| allbirds-greenhouse | greenhouse | allbirds | board did not answer |
| poshmark-greenhouse | greenhouse | poshmark | no postings |
| wish-greenhouse | greenhouse | wish | board did not answer |
| bumble-greenhouse | greenhouse | bumble | board did not answer |
| sonos-greenhouse | greenhouse | sonos | board did not answer |
| tonal-greenhouse | greenhouse | tonal | board did not answer |
| classdojo-greenhouse | greenhouse | classdojo | board did not answer |
| betterup-greenhouse | greenhouse | betterup | board did not answer |
| instructure-greenhouse | greenhouse | instructure | board did not answer |
| age-of-learning-greenhouse | greenhouse | ageoflearning | board did not answer |
| brilliant-ashby | ashby | brilliant | board did not answer |
| telnyx-greenhouse | greenhouse | telnyx | board did not answer |
| aircall-lever | lever | aircall | board did not answer |
| telnyx-ashby | ashby | telnyx | board did not answer |
| wikimedia-foundation-greenhouse | greenhouse | wikimedia | no US postings |
| rebellion-defense-greenhouse | greenhouse | rebelliondefense | no postings |
| truss-greenhouse | greenhouse | truss | board did not answer |
| form-energy-greenhouse | greenhouse | formenergy | board did not answer |
| helion-energy-greenhouse | greenhouse | helionenergy | board did not answer |
| span-greenhouse | greenhouse | span | board did not answer |
| aurora-solar-greenhouse | greenhouse | aurorasolar | board did not answer |
| uplight-greenhouse | greenhouse | uplight | board did not answer |
| terrapower-greenhouse | greenhouse | terrapower | board did not answer |
| arcadia-ashby | ashby | arcadia | board did not answer |
| built-technologies-greenhouse | greenhouse | builttechnologies | board did not answer |
| juniper-square-greenhouse | greenhouse | junipersquare | board did not answer |
| better-greenhouse | greenhouse | better | board did not answer |
| matterport-greenhouse | greenhouse | matterport | board did not answer |
| procore-greenhouse | greenhouse | procore | board did not answer |
| skydio-greenhouse | greenhouse | skydio | board did not answer |
| boom-supersonic-greenhouse | greenhouse | boomsupersonic | board did not answer |
| rivian-greenhouse | greenhouse | rivian | board did not answer |
| absci-greenhouse | greenhouse | absci | board did not answer |
| verily-greenhouse | greenhouse | verily | board did not answer |
| tempus-ai-greenhouse | greenhouse | tempusai | board did not answer |
| included-health-ashby | ashby | includedhealth | board did not answer |
| cedar-ashby | ashby | cedar | board did not answer |
| devoted-health-ashby | ashby | devoted | board did not answer |
| cityblock-ashby | ashby | cityblock | board did not answer |
| datavant-ashby | ashby | datavant | board did not answer |
| two-sigma-ashby | ashby | twosigma | board did not answer |
| citadel-securities-greenhouse | greenhouse | citadelsecurities | board did not answer |
| susquehanna-greenhouse | greenhouse | sig | board did not answer |

## Failed the first check (run 49487464912) and dropped before this run

| Target | Reason |
| --- | --- |
| grammarly-greenhouse | board did not answer |
| udemy-greenhouse | board did not answer |
| khan-academy-greenhouse | no US postings |
| nerdwallet-greenhouse | board did not answer |
| marqeta-greenhouse | board did not answer |
| squarespace-greenhouse | no US postings |
| dbt-labs-greenhouse | board did not answer |
| abnormal-security-greenhouse | board did not answer |
| arctic-wolf-greenhouse | board did not answer |
| chainalysis-greenhouse | board did not answer |
| aurora-innovation-greenhouse | board did not answer |
| joby-aviation-greenhouse | board did not answer |
| tempus-greenhouse | board did not answer |
| devoted-health-greenhouse | board did not answer |
| cityblock-health-greenhouse | board did not answer |
| included-health-greenhouse | board did not answer |
| hinge-health-greenhouse | board did not answer |
| color-health-greenhouse | board did not answer |
| benchling-greenhouse | board did not answer |
| insitro-greenhouse | board did not answer |
| 23andme-greenhouse | board did not answer |
| grail-greenhouse | board did not answer |
| etsy-greenhouse | board did not answer |
| warby-parker-greenhouse | board did not answer |
| thredup-greenhouse | board did not answer |
| gopuff-greenhouse | board did not answer |
| wayfair-greenhouse | board did not answer |
| strava-greenhouse | board did not answer |
| betterment-greenhouse | no US postings |
| acorns-greenhouse | board did not answer |
| circle-greenhouse | board did not answer |
| adyen-greenhouse | no US postings |
| two-sigma-greenhouse | board did not answer |
| thoughtworks-greenhouse | board did not answer |
| ad-hoc-greenhouse | board did not answer |
| arcadia-greenhouse | board did not answer |
| commonwealth-fusion-systems-greenhouse | board did not answer |
| opendoor-greenhouse | board did not answer |
| bilt-rewards-greenhouse | board did not answer |
| clickhouse-greenhouse | board did not answer |
| sentry-greenhouse | board did not answer |
| amplitude-greenhouse | board did not answer |
| postman-greenhouse | board did not answer |
| cribl-greenhouse | board did not answer |
| alation-greenhouse | board did not answer |
| monte-carlo-greenhouse | board did not answer |
| lambda-greenhouse | board did not answer |
| datavant-greenhouse | board did not answer |
| abridge-greenhouse | board did not answer |
| headway-greenhouse | board did not answer |
| cedar-greenhouse | board did not answer |
| thumbtack-greenhouse | board did not answer |
| wealthsimple-greenhouse | board did not answer |
| plaid-lever | board did not answer |
| netflix-lever | board did not answer |
| shield-ai-lever | no postings |
| upwork-lever | board did not answer |
| whoop-lever | no postings |
| voleon-lever | no postings |
| bluecore-lever | board did not answer |
| kong-lever | board did not answer |
| mistral-ai-lever | board did not answer |
| quora-lever | board did not answer |
| eventbrite-lever | board did not answer |
| attentive-lever | board did not answer |
| nerdy-lever | board did not answer |
| weights-biases-lever | board did not answer |
| highspot-lever | no postings |
| tala-lever | no US postings |
| saildrone-lever | board did not answer |
| hadrian-lever | board did not answer |
| shopmonkey-lever | board did not answer |
| fanatics-lever | board did not answer |
| cred-lever | no US postings |
| mindbody-lever | board did not answer |
| levels-lever | board did not answer |
| sword-health-lever | no postings |
| atlassian-lever | board did not answer |
| deel-ashby | no postings |
| cursor-ashby | board did not answer |
| confluent-ashby | no postings |
| rippling-ashby | board did not answer |
| dagster-labs-ashby | board did not answer |
| mercury-ashby | no postings |
| lattice-ashby | board did not answer |
| retool-ashby | board did not answer |
| chainguard-ashby | board did not answer |
| cerebral-ashby | board did not answer |
| nourish-ashby | board did not answer |
| spring-health-ashby | board did not answer |
| function-health-ashby | no postings |
| glean-ashby | board did not answer |
| ironclad-ashby | board did not answer |
| bilt-ashby | board did not answer |
| evenup-ashby | board did not answer |
| abacus-ashby | board did not answer |
| newsela-ashby | board did not answer |
| quizlet-ashby | board did not answer |
| masterclass-ashby | board did not answer |
| teachable-ashby | board did not answer |
| ambience-healthcare-ashby | board did not answer |
| thatch-ashby | board did not answer |
| huntress-ashby | board did not answer |
| island-ashby | board did not answer |
