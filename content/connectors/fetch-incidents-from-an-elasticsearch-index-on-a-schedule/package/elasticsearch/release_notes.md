#### What's Fixed in 4.0.2
- requirements.txt now lists elasticsearch-dsl, which operations.py imports. FortiSOAR does not ship it, so on a box without it the connector failed to load.

#### What's Improved
- Added new actions: "Get Alerts List", "Set Alert Status", "Apply Alert Tags", "Assign or Unassign Users from Alerts".
- Added data ingestion support to fetch Alerts from ElasticSearch/Kibana.