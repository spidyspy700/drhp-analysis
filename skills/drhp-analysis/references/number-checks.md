# Number checks: recompute, don't trust

Use Python for the sums, not mental arithmetic. Show the working in the report so the reader can repeat it.
Label your own results **calculated**. Keep the document's unit (₹ million, lakh or crore) beside the crore figure:
₹10 million = ₹1 crore; ₹100 lakh = ₹1 crore.

## First: get the columns right
About a third of these tables put the oldest year first. Before any trend, prove the order with a number that fits only one way
(receivable days given elsewhere, share capital after a bonus, the audit date). If you can't, say so and state no trend.

The extracted text keeps every word, but not always the table. Look at the page image when:
- a row has fewer cells than its neighbours: a blank or dash cell is gone and later figures seem to move one column left (ageing tables do this, with "Not due" blank in some years);
- a figure is cut over two lines in a narrow cell ("1,982.1" above "4"). The files say CHECK ON THE IMAGE where the script suspects it; it can miss some, and it never joins the parts;
- a row of figures has no label beside it, or two headings run together.

## The checks that matter most

| # | Check | How | Worth asking when |
|---|---|---|---|
| 1 | Profit → cash | operating cash flow (CFO) ÷ profit after tax (PAT), each year and 3-year total | total below ~0.7, or CFO negative in 2 of 3 years |
| 2 | What drove CFO | largest working-capital line ÷ CFO | one line is more than half |
| 3 | Receivable days | receivables ÷ revenue × 365 | rising while revenue rises |
| 4 | Inventory days | inventory ÷ cost of goods × 365 | rising, or far above peers |
| 5 | Margin jump | EBITDA and PAT margin by year | last year far above earlier two, without a stated cause |
| 6 | One-off income | other + exceptional income ÷ profit before tax | above ~10%, or bunched in the last year |
| 7 | Estimate changes | depreciation ÷ gross assets; loss allowance ÷ receivables | falls in the last year |
| 8 | Related parties | sales, purchases, loans, rent ÷ revenue (or total of that line) | above ~10%, or rising |
| 9 | Contingent liabilities + disputes | each ÷ net worth | above ~20% |
| 10 | Dilution | profit ÷ post-issue shares | EPS drops sharply from the table |
| 11 | Late sales | receivables under 6 months ÷ yearly revenue (ageing note) | above ~35%. Even billing collected in 90 days gives ~25%; above 50% means the whole second half is unpaid |
| 12 | Unbilled revenue | unbilled or contract assets ÷ revenue | above ~10%, or new in the last year |
| 13 | Tax against profit | tax ÷ profit before tax, each year | far below ~25% with no reason given |
| 14 | Advances | loans and advances given, year on year | jumps in the last year. To whom? |

Always run 1, 3, 11 and 14 together: profit up, cash down, fresh receivables up is the strongest pattern a reader can see without outside help.

The "worth asking" levels are rules of thumb for choosing what to read next, **not** legal limits or proof. Say so if you quote one.
Lenders, insurers, loss-making companies and others need different checks: see [company-types](company-types.md).

## Break up the cash flow (when check 1 or 2 stands out)
CFO = profit before tax + non-cash items ± each working-capital line − tax paid. List them for each year in one table, largest first. The line that explains the gap is the question. Then look
at what is **outside** CFO: supplier finance, bills discounted, interest paid shown under financing.

## Roll the receivables ageing forward
Money that is 1 to 2 years overdue this March was 0 to 1 year overdue last March. So this year's "1-2 years" ÷ last year's "under 1 year" = the share still unpaid after twelve months. Do the same one step along. A bucket larger than the
one that fed it means the table is wrong or was re-cut. Then compare everything over a year with the loss allowance and with one year's profit. Steady "receivable days" can hide this completely.
Read these tables as an image: a blank "not due" column shifts every figure in the text.

## Rebuild net worth
Opening net worth + profit + new shares at issue price − dividends − buy-backs ± other comprehensive income = closing net worth. A gap means an adjustment straight to reserves: find the note.

## Does the document agree with itself?
- Summary or abridged version against the restated statements, line by line. **Highest yield check.**
- Tables add up; percentages add to 100; assets = equity + liabilities; closing cash = balance-sheet cash.
- The same fact in several places: customer share (risk factors / business / notes), number of employees, capacity, number of cases, order book.
- Customer table: share × revenue = amount shown? Does the total match the share quoted in the risk factors and the MD&A? Are sales shown net of purchases?
- The same firm in the customer, supplier and related-party tables: do the amounts agree?
- Projected working capital: actual days against assumed days, and is the money really short, or already covered by cash held?
- Objects add up to net proceeds; yearly schedule adds up to each object.
- Share count: start from incorporation and add every allotment to reach today's number.
- KPIs rebuilt from the restated accounts using the document's own definition.

## Objects of the issue
- Planned capex ÷ average yearly capex of the last 3 years. A large multiple is a question about ability to execute.
- **Sales hidden in the working-capital plan:** average projected receivables ÷ assumed days × 365 = the revenue the company is assuming. It may not print a forecast, but this is one. Compare it with past growth.
- **Implied lowest price:** (named objects) ÷ (maximum new shares), before expenses. Only arithmetic: say so, and never call it a target.
- Current capacity use against new capacity. How many years of past growth fill it?
- If every object splits across years in the same ratio, the schedule was worked back from a total.
- Cash already held against money being raised.
- Interest saved = loan repaid × rate. Compare it with profit: is the promised gain large or small?

## Price (only when a band exists, so normally RHP)
- Post-issue P/E = cap price ÷ (latest full-year PAT ÷ post-issue shares). Do the same for each peer from the document's own table.
- Prices of past share issues must be on today's share count. A company table that mixes shares from before and after a bonus can show a huge average cost. Recompute it.
- Cap price ÷ sellers' average cost, and ÷ price of the last deals.
- For a DRHP write: "Price band not in the draft." Do not use grey-market or news prices.

## Before calling a mismatch
1. Same date, same unit, same basis (standalone / consolidated / proforma)?
2. A difference of 1 or 2 in the last digit is rounding. Group these and move on.
3. In tables where one name covers several rows, the text puts the name beside the middle row. Look at the page image before saying whose figure it is.
4. Doubtful digit → `image … --dpi 300 --crop` and look at it.
5. Still different → write **"does not match: needs an explanation"**, give both figures and pages, and one innocent reason that could explain it.
