# Third-party material

Some files here contain material from the API providers whose results the study mocks. This page says what comes from whom, and on what terms. The study isn't affiliated with or endorsed by any of them, and their names and trademarks are their own.

## What was used

- **`schemas/`** holds the response structure of each action, extracted from the provider's published API spec. `scripts/build_schemas.py` changed it: it converts the structure to JSON Schema, keeps only the keywords that constrain a response, and drops descriptions, examples, and distant references.
- **`fixtures/` and `data/`** hold made-up results that follow those structures. For Stripe, Paddle, Intercom, and GitHub, some start from the provider's published example, with the values that matter replaced. [fixtures/SOURCES.md](fixtures/SOURCES.md) says which.

## Providers with an open license

| Provider | Source | License | Material |
|---|---|---|---|
| Stripe | [stripe/openapi](https://github.com/stripe/openapi) | [MIT](licenses/stripe.txt) | Schemas, examples |
| GitHub | [github/rest-api-description](https://github.com/github/rest-api-description) | [MIT](licenses/github.txt) | Schemas, examples |
| Intercom | [intercom/Intercom-OpenAPI](https://github.com/intercom/Intercom-OpenAPI) | [MIT](licenses/intercom.txt) | Schemas, examples |
| Cal.com | [calcom/cal.diy](https://github.com/calcom/cal.diy) | [MIT](licenses/calcom.txt) | Schemas |
| Paddle | [PaddleHQ/paddle-openapi](https://github.com/PaddleHQ/paddle-openapi) | [Apache 2.0](licenses/paddle.txt) | Schemas, examples |

## Providers whose spec states no license

Google Calendar, Calendly, Shopify, and Zendesk publish their specs without a license. The files in `schemas/` for these four hold only field names, types, and allowed values. This repository grants no rights to them. Before you reuse them, check the provider's terms.

## HubSpot

HubSpot [says](https://github.com/HubSpot/HubSpot-public-api-spec-collection#license) that its specs are proprietary and not licensed for external use, so the schemas extracted from them aren't in this repository. The HubSpot fixtures were written for this study, and don't start from a HubSpot example. To build the schemas on your computer, first check that HubSpot's terms allow your use, then run:

```bash
uv run python scripts/build_schemas.py --app hubspot
```

## Report a problem

If you own any of this material and want it changed or removed, open an issue.

The exact version and address of every spec are in [config/specs.yaml](config/specs.yaml).
