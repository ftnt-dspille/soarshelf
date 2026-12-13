#### Cisco ASA Connector 2.1.6

- Released through the soarshelf release workflow: the published package holds only the files FortiSOAR runs.

#### Cisco ASA Connector 2.1.2

- Block IP checks addresses with the Python standard library, so the connector no longer needs the validators package.

#### Cisco ASA Connector 2.1.1

- The sample playbooks now use documentation addresses (192.0.2.x) instead of real-looking addresses.

#### The following enhancements have been made to the Cisco ASA Connector in version 2.1.0:

- Added the following operation:
  - Execute API Request: calls any Cisco ASA REST API endpoint with the configured credentials. A full URL is refused, so the credentials only go to the configured server.
