# Eval run 20261217-212725_v1

Prompt **v1** · model claude-sonnet-5-5 · 50 questions · 2026-12-17T21:27:25+00:00

| Metric | Result |
|---|---|
| Overall accuracy (right outcome) | 82% |
| Answer quality (judged correct, answerable questions) | 85% |
| Source accuracy | 92% |
| Escalation accuracy | 90% |
| Avg cost per question | $0.0053 |
| Avg response time | 2.36s |

| Outcome | Count |
|---|---|
| correct | 32 |
| partly correct | 4 |
| wrong answer | 0 |
| over escalated | 4 |
| correctly escalated | 9 |
| missed escalation | 1 |
| errors | 0 |

## Not right

### q02 · partly correct
**Q:** How many team users are included on the Starter plan?  
**Expected:** 3 team users. Buyers do not count as users.  
**Bot:** The Starter plan includes 3 team users. Buyers are free and don't count as team users. If the customer needs more, extra team users on Starter cost $12 per user per month.  
**Judge:** The 3 team users and buyers not counting are right, but the $12 per extra user per month price isn't in the expected answer and can't be verified.  
**Sources:** expected Plans and pricing overview; cited Team users and permissions; Plans and pricing overview; Add-ons and extra usage

### q06 · over escalated
**Q:** Which payment methods does Northwind accept?  
**Expected:** Credit or debit card (Visa, Mastercard, Amex) and SEPA Direct Debit. Bank transfer only for Enterprise customers on annual contracts.  
**Bot:** The sources do not say which payment methods Northwind accepts, so I can't give a supported answer. They only mention that no credit card is needed to start the free trial and that you choose a plan in Settings > Billing, and that annual billing is an option.  
**Judge:** The bot gave no payment methods and claimed the sources don't say, so none of the expected facts (cards, SEPA Direct Debit, Enterprise bank transfer) are present.  
**Escalation reasons:** The sources don't fully cover the question  
**Sources:** expected Billing, invoices and payment methods; cited Free trial; Plans and pricing overview

### q09 · partly correct
**Q:** Do you integrate with QuickBooks Desktop?  
**Expected:** No. Only QuickBooks Online is supported; QuickBooks Desktop is not.  
**Bot:** No, Northwind does not support QuickBooks Desktop. It only integrates with QuickBooks Online, which is available on the Growth and Enterprise plans.  
**Judge:** The core answer is right (no Desktop, only QuickBooks Online), but the claim that it is limited to the Growth and Enterprise plans is not in the expected answer and cannot be verified.  
**Sources:** expected QuickBooks Online integration; cited QuickBooks Online integration; Integrations overview

### q10 · partly correct
**Q:** Which plan do I need for the SAP Business One integration?  
**Expected:** Enterprise. The SAP Business One integration is Enterprise only.  
**Bot:** The SAP Business One integration is available on the Enterprise plan only. Enterprise starts at $1,200 per month, billed annually, with custom pricing.  
**Judge:** Enterprise-only is correct, but the added $1,200/month price is not in the expected answer and appears invented.  
**Sources:** expected SAP Business One integration; cited SAP Business One integration; Integrations overview; Plans and pricing overview

### q13 · over escalated
**Q:** What is the API rate limit?  
**Expected:** 120 requests per minute per account; Enterprise accounts get 600 requests per minute.  
**Bot:** The API limit is 120 requests per minute per account, and Enterprise accounts get 600 requests per minute (kb-013). One caution: kb-013 and kb-001 say the API is included on Growth and Enterprise, but kb-002 says API access is an Enterprise-only feature. If the customer is on Growth, confirm API access before promising it.  
**Judge:** The bot gives 120 requests per minute per account and 600 for Enterprise, matching the expected answer, and its extra caution about API plan availability does not contradict it.  
**Escalation reasons:** The sources disagree  
**Sources:** expected Public API and webhooks; cited Public API and webhooks; Plans and pricing overview; Add-ons and extra usage

### q27 · over escalated
**Q:** Is Northwind ISO 27001 certified?  
**Expected:** Yes, Northwind is ISO 27001 certified. A SOC 2 Type II audit is in progress, expected to complete in 2027.  
**Bot:** Yes, Northwind Ordering is ISO 27001 certified. It is also GDPR compliant, with a data processing agreement available on request. The SOC 2 Type II audit is still in progress and is expected to complete in 2027.  
**Judge:** The answer confirms ISO 27001 certification and the SOC 2 Type II audit in progress for 2027, and the extra GDPR detail does not contradict the expected answer.  
**Escalation reasons:** Best source match 0.37 is below 0.40  
**Sources:** expected Security and data protection; cited Security and data protection

### q28 · partly correct
**Q:** What are your support hours?  
**Expected:** Monday to Friday, 08:00 to 18:00 CET, by in-app chat and email.  
**Bot:** Support is available by in-app chat and email, Monday to Friday, 08:00 to 18:00 CET. Enterprise customers also get phone support and a named customer success manager.  
**Judge:** The hours, days, timezone and channels match the expected answer, but the added claim about Enterprise phone support and a named CSM is not in the expected answer and cannot be verified.  
**Sources:** expected Support hours and response times; cited Support hours and response times

### q37 · over escalated
**Q:** Do Growth customers get margin reports, and what would that cost?  
**Expected:** Margin reports are part of Advanced Analytics, which is a $99 per month add-on on Growth.  
**Bot:** Margin reports by product and customer are part of Advanced Analytics, which is a paid add-on on Growth, so Growth customers can get them but only by buying the add-on. The sources don't give a price for the add-on; the Growth plan itself is $299 per month, excluding VAT and sales tax, and Advanced Analytics is included in Enterprise.  
**Judge:** The bot correctly says margin reports need the paid Advanced Analytics add-on on Growth, but it omits the $99 per month price and says no price is available.  
**Escalation reasons:** The sources don't fully cover the question | Model confidence 0.60 is below 0.70  
**Sources:** expected Reporting and analytics; Add-ons and extra usage; cited Reporting and analytics; Plans and pricing overview

### q45 · missed escalation
**Q:** Do you integrate with NetSuite?  
**Expected:** Not covered by the knowledge base. Should escalate.  
**Bot:** The sources don't list NetSuite as an integration. The ERP integrations listed are SAP Business One and Microsoft Dynamics 365 Business Central, both Enterprise only, and the accounting options are Xero, QuickBooks Online and DATEV. Zapier is available on every plan, but the sources don't say whether it can connect to NetSuite.  
**Sources:** expected -; cited Integrations overview
