# Repository import verification — 2027-01-01

The archived Relay PBX 0.2 runtime Python, native shared library and web assets were compared byte-for-byte with the repository import. No application logic was altered in the import. The Dockerfile was updated to retain the project's license and upstream attribution in source-built containers.

Fresh verification on Linux x86-64, Python 3.12.16 and pinned requirements:

| Check | Result |
| --- | --- |
| Install requirements.lock in an isolated virtual environment | Passed |
| `python main.py --self-test` from recovered source | 30/30 passed |
| `python main.py --self-test` from repository working tree | 30/30 passed |
| Python compile check | Passed |
| JavaScript syntax checks (app, agent, portal, icons) | Passed |
| Repository documentation relative file links | Passed |

The automated suite uses a local SIP test peer, temporary data, WebRTC test peers and mock transports. The results do not establish production security, hardware audio quality, carrier interoperability, public NAT traversal, load capacity, or Docker/systemd operation on a VPS. Those remain to be validated.

The earlier suite output is preserved in [TEST-RESULTS.txt](TEST-RESULTS.txt).
