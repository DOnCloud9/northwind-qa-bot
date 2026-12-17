# Eval run 20261217-213121_v1

Prompt **v1** · model claude-sonnet-5-5 · judge j2 · 50 questions · 2026-12-17T21:31:21+00:00

| Metric | Result |
|---|---|
| Overall accuracy (right outcome) | 92% |
| Answer quality (judged correct, answerable questions) | 95% |
| Source accuracy | 95% |
| Escalation accuracy | 94% |
| Avg cost per question | $0.0056 |
| Avg response time | 2.53s |

| Outcome | Count |
|---|---|
| correct | 36 |
| partly correct | 1 |
| wrong answer | 0 |
| over escalated | 3 |
| correctly escalated | 10 |
| missed escalation | 0 |
| errors | 0 |

## Not right

### q13 · over escalated
**Q:** What is the API rate limit?  
**Expected:** 120 requests per minute per account; Enterprise accounts get 600 requests per minute.  
**Bot:** The API limit is 120 requests per minute per account, and Enterprise accounts get 600 requests per minute (kb-013). Be careful about which plans include the API: kb-013 and kb-001 say Growth and Enterprise, but kb-002 says API access is an Enterprise feature only.  
**Judge:** The bot gives 120 requests per minute per account and 600 for Enterprise, matching the expected answer, and its note on the conflicting plan availability between articles is accurate.  
**Escalation reasons:** The sources disagree  
**Sources:** expected Public API and webhooks; cited Public API and webhooks; Plans and pricing overview; Add-ons and extra usage  
**Retrieved:** Public API and webhooks (0.69); Plans and pricing overview (0.44); Public API and webhooks (0.31); Public API and webhooks (0.29); Add-ons and extra usage (0.31); Team users and permissions (0.26)

### q27 · partly correct
**Q:** Is Northwind ISO 27001 certified?  
**Expected:** Yes, Northwind is ISO 27001 certified. A SOC 2 Type II audit is in progress, expected to complete in 2027.  
**Bot:** Yes, Northwind is ISO 27001 certified. It is also GDPR compliant, with a data processing agreement available on request.  
**Judge:** The bot correctly confirms ISO 27001 and its GDPR/DPA extra is supported by the article, but it omits the SOC 2 Type II audit in progress, expected to complete in 2027.  
**Sources:** expected Security and data protection; cited Security and data protection  
**Retrieved:** Security and data protection (0.37); Integrations overview (0.35); Plans and pricing overview (0.34); The Northwind Buyer app (0.29); Shopify integration (0.29); Public API and webhooks (0.29)

### q37 · over escalated
**Q:** Do Growth customers get margin reports, and what would that cost?  
**Expected:** Margin reports are part of Advanced Analytics, which is a $99 per month add-on on Growth.  
**Bot:** Margin reports are part of Advanced Analytics, which Growth customers can get only as a paid add-on; it is not included in the Growth plan itself. Growth costs $299 per month, but the sources do not give a price for the Advanced Analytics add-on, so I can't quote what the margin reports would cost.  
**Judge:** The bot correctly says margin reports are in the Advanced Analytics add-on on Growth, but it omits the expected $99 per month price, saying the sources don't give one.  
**Escalation reasons:** The sources don't fully cover the question  
**Sources:** expected Reporting and analytics; Add-ons and extra usage; cited Reporting and analytics; Plans and pricing overview  
**Retrieved:** Reporting and analytics (0.46); Reporting and analytics (0.40); Plans and pricing overview (0.43); Customer-specific pricing and price lists (0.38); Support hours and response times (0.31); Free trial (0.35)

### q39 · over escalated
**Q:** If a buyer orders after the cut-off and the order is below the minimum, what happens?  
**Expected:** It moves to the next delivery day unless the supplier approves it as a late order, and the supplier's minimum-order rule applies: block it or allow it with a delivery fee.  
**Bot:** An order placed after the cut-off moves to the next delivery day unless the supplier approves it as a late order. Separately, if the order is below the minimum, the supplier's setting decides whether it is blocked until the buyer adds more items or allowed with a delivery fee. The sources do not say how the two rules interact, for example whether an approved late order still has to meet the minimum.  
**Judge:** The bot covers both key facts (next delivery day unless approved as late; block or allow with delivery fee), and its note that the interaction is unspecified is consistent with the articles.  
**Escalation reasons:** The sources don't fully cover the question  
**Sources:** expected Order cut-off times and delivery days; Minimum order values and delivery fees; cited Order cut-off times and delivery days; Minimum order values and delivery fees  
**Retrieved:** Minimum order values and delivery fees (0.48); Order cut-off times and delivery days (0.55); Standing orders (0.42); Out-of-stock items and substitutions (0.43); The Northwind Buyer app (0.34); The Northwind Buyer app (0.30)
