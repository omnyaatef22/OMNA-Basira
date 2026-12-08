# Basira · بصيرة — an AI business analyst on n8n

Part of [OMNA Automation Studio](https://omnyaatef22.github.io/OMNA-Automation-Projects/). Work in progress.

Data: [Online Retail II](https://archive.ics.uci.edu/dataset/502/online+retail+ii) — Chen, D. (2012), UCI Machine Learning Repository, CC BY 4.0.
Real transactions of a UK online gift-ware retailer, Dec 2009 – Dec 2011, cleaned to 1,033,036 lines (exact duplicates removed, each line tagged as product sale, postage, discount, bad debt, fee or adjustment).

- `data/` — load-ready CSV chunks (lines, products, customers)
- `sql/schema.sql` — core / analytics / app schemas, the business clock, and the read-only SQL guard
- `sql/kpis.sql` — daily KPI builder
