"""Write a new host-encrypted credential, with no plaintext file or command argument."""

import os
import secrets
import subprocess
import sys

from chatveil.sandbox import restrict


def issue(path):
    restrict(local=True)
    protected = subprocess.run(
        ["/usr/bin/systemd-creds", "encrypt", "--name=master", "--with-key=host", "-", "-"],
        input=secrets.token_bytes(32),
        stdout=subprocess.PIPE,
        check=True,
    ).stdout
    if not protected:
        raise RuntimeError("credential issuance failed")
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as stream:
        stream.write(protected)
        stream.flush()
        os.fsync(stream.fileno())


if __name__ == "__main__":
    issue(sys.argv[1])
