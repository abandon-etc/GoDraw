Certificates for the tests only (see fake_github.py). Nothing but the tests
trusts ca.pem, which signed the other two, and its private key was deleted.
