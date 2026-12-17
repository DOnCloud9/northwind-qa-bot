# Eval run 20261217-213425_v3

Prompt **v3** · model claude-sonnet-5-5 · judge j2 · 50 questions · 2026-12-17T21:34:25+00:00

| Metric | Result |
|---|---|
| Overall accuracy (right outcome) | 94% |
| Answer quality (judged correct, answerable questions) | 95% |
| Source accuracy | 95% |
| Escalation accuracy | 96% |
| Avg cost per question | $0.0065 |
| Avg response time | 2.09s |

| Outcome | Count |
|---|---|
| correct | 37 |
| partly correct | 1 |
| wrong answer | 0 |
| over escalated | 2 |
| correctly escalated | 10 |
| missed escalation | 0 |
| errors | 0 |

## Not right

### q27 · partly correct
**Q:** Is Northwind ISO 27001 certified?  
**Expected:** Yes, Northwind is ISO 27001 certified. A SOC 2 Type II audit is in progress, expected to complete in 2027.  
**Bot:** Yes, Northwind Ordering is ISO 27001 certified.  
**Judge:** The bot correctly confirms ISO 27001 certification but omits that a SOC 2 Type II audit is in progress and expected to complete in 2027.  
**Sources:** expected Security and data protection; cited Security and data protection  
**Retrieved:** Security and data protection (0.37); Integrations overview (0.35); Plans and pricing overview (0.34); The Northwind Buyer app (0.29); Shopify integration (0.29); Public API and webhooks (0.29)

### q32 · over escalated
**Q:** A Starter customer wants to connect Xero. Can they, and what happens if they upgrade?  
**Expected:** Not on Starter; Xero needs Growth or Enterprise. An upgrade takes effect immediately with a prorated charge for the rest of the billing period.  
**Bot:** No, the Xero integration isn't available on Starter; it's included on Growth and Enterprise. If they upgrade, the change takes effect immediately and they're charged a prorated amount for the rest of the current billing period, after which they can connect Xero under Settings > Integrations > Xero using a Xero user with the adviser role. Moving to Enterprise requires contacting sales, and it begins with an implementation project.  
**Judge:** The bot correctly says Xero needs Growth or Enterprise and that upgrades take effect immediately with a prorated charge, and its extra details (adviser role, Settings > Integrations, Enterprise via sales with an implementation project) are supported by the articles.  
**Escalation reasons:** The sources don't fully cover the question  
**Sources:** expected Xero integration; Upgrading and downgrading your plan; cited Xero integration; Upgrading and downgrading your plan  
**Retrieved:** Xero integration (0.45); Xero integration (0.57); Xero integration (0.44); Upgrading and downgrading your plan (0.30); Onboarding packages (0.30); Zapier integration (0.28)

### q37 · over escalated
**Q:** Do Growth customers get margin reports, and what would that cost?  
**Expected:** Margin reports are part of Advanced Analytics, which is a $99 per month add-on on Growth.  
**Bot:** Margin reports by product and customer are part of Advanced Analytics, which is a paid add-on on Growth rather than included. It is included in Enterprise, which starts at $1,200 per month billed annually. The sources don't give a price for the Advanced Analytics add-on on Growth, so the rep would need to confirm that cost elsewhere.  
**Judge:** It correctly says margin reports are in Advanced Analytics, a paid add-on on Growth, but it omits the expected $99 per month price and says the cost is unknown.  
**Escalation reasons:** The sources don't fully cover the question | Model confidence 0.60 is below 0.70  
**Sources:** expected Reporting and analytics; Add-ons and extra usage; cited Reporting and analytics; Plans and pricing overview  
**Retrieved:** Reporting and analytics (0.46); Reporting and analytics (0.40); Plans and pricing overview (0.43); Customer-specific pricing and price lists (0.38); Support hours and response times (0.31); Free trial (0.35)
