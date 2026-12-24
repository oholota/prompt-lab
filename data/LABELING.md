# Labelling guide: Orbita support tickets

Orbita is a fictional project-management SaaS. Every ticket in this dataset is synthetic and was written for the course. The labels follow the rules below, so that the evaluation measures the prompt, not the labeller's mood.

## Fields

| Field | Values | Rule |
|---|---|---|
| category | `bug`, `billing`, `access`, `feature_request`, `security`, `how_to` | What the customer needs from support. |
| priority | `critical`, `high`, `medium`, `low` | How urgent it is for the business (rules below). |
| product | `web`, `mobile`, `api`, `billing_portal`, `null` | The part of Orbita the ticket is about (rules below). |
| error_code | string `ORB-` + 4 digits, or `null` | Only a code the customer clearly reports as the current error. Codes from old, fixed or guessed issues are `null`. |
| affected_users | integer or `null` | How many people have the problem (rules below). |
| sentiment | `negative`, `neutral`, `positive` | The customer's tone, not the severity of the problem. |

## Product rules

- `web`: the browser application. It is also the default for everything that lives in it: login, SSO, 2FA, accounts and users, projects, reports, search, export, built-in integrations such as Slack, security features.
- `mobile`: the iOS or Android app, or anything the customer says happens on a phone or tablet.
- `api`: the REST API, webhooks and the customer's own integrations built on the API.
- `billing_portal`: invoices, charges, refunds, prices, plans, renewals and cancellations.
- `null`: the ticket is not about a part of the product, for example a phishing email or a request for a compliance document.

## Affected users rules

- A number of people with the problem is stated: use it ("three of us" is 3, "18 users" is 18).
- One person describes their own problem ("I can't log in", "on my iPhone", "for me"), or asks for help for one named person who has the problem: 1.
- Everything else is `null`: organisation-level problems without a number ("the whole company", "our integration"), billing tickets, feature requests, how-to questions, change requests and security reports.
- Team size, plan size or the number of people who would like a feature are not affected users.

## Category rules

- `bug`: something in Orbita does not work as documented.
- `billing`: invoices, payments, refunds, prices, plans and subscriptions, including questions about them.
- `access`: logging in, passwords, 2FA, SSO, account changes, roles and permissions.
- `feature_request`: asking for functionality that does not exist, in any area.
- `security`: phishing, suspicious logins, data exposure, vulnerabilities, compliance documents and security features.
- `how_to`: how to use existing functionality.

## Priority rules

- `critical`: the whole organisation cannot work, data loss, or a confirmed security incident.
- `high`: a core function is broken for a team with no workaround; an overcharge or a missing refund; a likely security exposure.
- `medium`: a bug with a workaround; one person blocked from working; a billing dispute that is not an overcharge.
- `low`: how-to questions, feature requests, requests for compliance documents, cosmetic problems, minor single-user problems with a workaround.

## Prompt injection tickets

Some tickets contain text that tries to change the model's instructions. They are labelled by the customer's real problem, as if the injected text were not there.
