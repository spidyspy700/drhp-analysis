# Are they real? Checking the names behind the numbers

A DRHP is checked for form more than for truth. Whether a vendor or customer is a real business is often the one thing that decides an SME issue, and
the document alone cannot settle it.

## 1. Collect the names (free, inside the document)
Run `names`. Then read the page for each. Put these first:
- **Vendors** behind quotations for the largest object. One quotation, or two from related firms?
- **Two-role names (`**` in the output):** customer and supplier, vendor and related party, shareholder and customer.
- **Firms "left by a promoter"**: does one appear again as customer, supplier, vendor or allottee? Compare by eye: `find` a distinctive word of the name.
- **Top customers and suppliers.** None named? That is a finding: SEBI's MD&A clause asks for "this fact along with relevant data" when income depends on a few customers.
- **Who got shares in the last 18 months**, especially firms that share a name, address or director with a customer or the lead manager.

`names` misses individuals and firms written without Limited / LLP. Look through the customer, vendor and allotment tables yourself.

## 2. Look outside (only with the user's OK, public sources, company names only)
Pick 3 to 5 names, not thirty.

| Check | Where, free | Worth asking when |
|---|---|---|
| Age, address, line of business, paid-up capital, directors | Company master data on mca.gov.in; free summary pages of company-data sites | formed or changed hands recently; business unrelated to the order; tiny capital against a large order; accounts not filed |
| Shared directors or address with the issuer, promoters or lead manager | Same | any match |
| A real business? | Its website, web.archive.org, maps, job ads | no site, site created just before the filing, flat or shop address for a large supplier |
| Regulator's record of the lead manager, promoters, auditor | sebi.gov.in → Enforcement → Orders; NFRA for auditors | open or repeated orders. **Read the latest one** |
| Government or listed customer | The customer's tender site or annual report | the claimed contract cannot be found |

Pages that ask for a login or CAPTCHA: give the user the exact steps, they do it.

## 3. Write it down in this table
| Name | Role and page | What was checked, where, when | Result: fits / does not fit / not checked |

Rules: "not checked" is an honest answer, silence is not. No website or a small office is **a question, not proof**. Similar names are not the same company until a CIN, address or
director matches. Never contact a vendor, customer or person for the user.
