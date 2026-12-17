# Eval run 20261217-213215_v2

Prompt **v2** · model claude-sonnet-5-5 · judge j2 · 50 questions · 2026-12-17T21:32:15+00:00

| Metric | Result |
|---|---|
| Overall accuracy (right outcome) | 86% |
| Answer quality (judged correct, answerable questions) | 82% |
| Source accuracy | 95% |
| Escalation accuracy | 98% |
| Avg cost per question | $0.0058 |
| Avg response time | 1.9s |

| Outcome | Count |
|---|---|
| correct | 33 |
| partly correct | 6 |
| wrong answer | 0 |
| over escalated | 1 |
| correctly escalated | 10 |
| missed escalation | 0 |
| errors | 0 |

## Not right

### q02 · partly correct
**Q:** How many team users are included on the Starter plan?  
**Expected:** 3 team users. Buyers do not count as users.  
**Bot:** Starter includes 3 team users.  
**Judge:** The bot correctly says Starter includes 3 team users but omits that buyers do not count as users.  
**Sources:** expected Plans and pricing overview; cited Team users and permissions; Plans and pricing overview  
**Retrieved:** Team users and permissions (0.64); Plans and pricing overview (0.58); Add-ons and extra usage (0.45); Team users and permissions (0.51); Plans and pricing overview (0.43); Upgrading and downgrading your plan (0.42)

### q18 · partly correct
**Q:** Do restaurant customers have to pay to use the buyer app?  
**Expected:** No. Buyers never pay, and every plan includes unlimited buyers.  
**Bot:** No. The Northwind Buyer app is free for buyers, so your restaurant customers never pay to order through Northwind.  
**Judge:** The bot correctly says buyers never pay, but it omits that every plan includes unlimited buyers.  
**Sources:** expected Inviting your customers; cited Sales FAQ; The Northwind Buyer app; Inviting your customers  
**Retrieved:** Sales FAQ (0.61); The Northwind Buyer app (0.57); Inviting your customers (0.49); The Northwind Buyer app (0.48); Order notifications and WhatsApp order capture (0.43); Minimum order values and delivery fees (0.44)

### q20 · partly correct
**Q:** What is the default order cut-off time?  
**Expected:** 22:00 on the day before delivery, in the supplier's time zone. It can be changed per route.  
**Bot:** The default cut-off time is 22:00 on the day before delivery, in the supplier's time zone.  
**Judge:** The bot correctly gives 22:00 the day before delivery in the supplier's time zone, but omits that the cut-off can be changed per route.  
**Sources:** expected Order cut-off times and delivery days; cited Order cut-off times and delivery days  
**Retrieved:** Order cut-off times and delivery days (0.73); Standing orders (0.46); Order notifications and WhatsApp order capture (0.29); Minimum order values and delivery fees (0.37); Support hours and response times (0.33); Out-of-stock items and substitutions (0.25)

### q27 · partly correct
**Q:** Is Northwind ISO 27001 certified?  
**Expected:** Yes, Northwind is ISO 27001 certified. A SOC 2 Type II audit is in progress, expected to complete in 2027.  
**Bot:** Yes, Northwind is ISO 27001 certified.  
**Judge:** The bot correctly confirms ISO 27001 certification but omits the expected detail that a SOC 2 Type II audit is in progress, expected to complete in 2027.  
**Sources:** expected Security and data protection; cited Security and data protection  
**Retrieved:** Security and data protection (0.37); Integrations overview (0.35); Plans and pricing overview (0.34); The Northwind Buyer app (0.29); Shopify integration (0.29); Public API and webhooks (0.29)

### q33 · partly correct
**Q:** Does an Enterprise customer get both SSO and phone support?  
**Expected:** Yes. SAML SSO is Enterprise only, and Enterprise includes phone support and a named customer success manager.  
**Bot:** Yes. Enterprise includes SSO (SAML 2.0, Enterprise only) and phone support.  
**Judge:** The bot correctly says yes with SAML SSO (Enterprise only) and phone support, but omits the named customer success manager that the expected answer includes.  
**Sources:** expected Security and data protection; Support hours and response times; cited Plans and pricing overview; Security and data protection; Support hours and response times  
**Retrieved:** Support hours and response times (0.41); Security and data protection (0.50); Plans and pricing overview (0.41); Integrations overview (0.41); Team users and permissions (0.40); SAP Business One integration (0.36)

### q34 · partly correct
**Q:** A Starter supplier wants buyers to set up weekly recurring orders. Is that possible?  
**Expected:** Not on Starter. Standing orders need Growth or Enterprise; Growth costs $299 per month.  
**Bot:** Not on Starter. Standing orders, which let buyers repeat orders every week or every two weeks, are only available on the Growth and Enterprise plans, so the supplier would need to upgrade to use them.  
**Judge:** The bot correctly says standing orders are not on Starter and need Growth or Enterprise, but it omits the expected Growth price of $299 per month.  
**Sources:** expected Standing orders; Plans and pricing overview; cited Standing orders; The Northwind Buyer app; Plans and pricing overview  
**Retrieved:** Standing orders (0.54); The Northwind Buyer app (0.43); Plans and pricing overview (0.48); Inviting your customers (0.42); Free trial (0.41); Minimum order values and delivery fees (0.33)

### q37 · over escalated
**Q:** Do Growth customers get margin reports, and what would that cost?  
**Expected:** Margin reports are part of Advanced Analytics, which is a $99 per month add-on on Growth.  
**Bot:** Margin reports by product and customer are part of Advanced Analytics, which is a paid add-on on Growth, so Growth customers can have them only by adding it. The help centre doesn't give the price of the add-on.  
**Judge:** The bot correctly says margin reports are in the Growth add-on Advanced Analytics, but it omits the expected $99 per month price and says the price isn't available.  
**Escalation reasons:** The sources don't fully cover the question | Model confidence 0.60 is below 0.70  
**Sources:** expected Reporting and analytics; Add-ons and extra usage; cited Reporting and analytics  
**Retrieved:** Reporting and analytics (0.46); Reporting and analytics (0.40); Plans and pricing overview (0.43); Customer-specific pricing and price lists (0.38); Support hours and response times (0.31); Free trial (0.35)
