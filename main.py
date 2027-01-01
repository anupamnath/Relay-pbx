"""Program entry for the packaged binary and source distribution."""

import argparse
import os
from server import main

if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(
        prog="relay-pbx", description="Relay PBX 0.4 • private network pilot"
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Run isolated local SIP, WebRTC, media and panel tests then exit",
    )
    args = parser.parse_args()
    if args.self_test:
        import unittest
        from tests.test_relay import Tests

        suite = unittest.defaultTestLoader.loadTestsFromTestCase(Tests)
        raise SystemExit(
            0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1
        )
    main()
