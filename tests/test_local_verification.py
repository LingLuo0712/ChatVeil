"""Verify the server's signed consent checks using throwaway test material only."""

import hashlib
import importlib.util
from pathlib import Path
import secrets
import tempfile
import unittest
from unittest.mock import Mock, patch

from chatveil.win_identity import ORIGIN, RP, verify


@unittest.skipUnless(importlib.util.find_spec("fido2"), "requires the windows extra")
class LocalVerification(unittest.TestCase):
    def test_signature_challenge_and_user_verification(self):
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec
        from fido2.cose import ES256
        from fido2.webauthn import (
            AttestedCredentialData,
            AuthenticationResponse,
            AuthenticatorAssertionResponse,
            AuthenticatorData,
            CollectedClientData,
            UserVerificationRequirement,
        )

        key = ec.generate_private_key(ec.SECP256R1())
        credential_id = secrets.token_bytes(32)
        public = AttestedCredentialData.create(
            bytes(16), credential_id, ES256.from_cryptography_key(key.public_key())
        )
        with tempfile.TemporaryDirectory() as tmp, patch("chatveil.win_identity.client") as client:
            path = Path(tmp) / "demo.bin"
            path.write_bytes(public)

            def assertion(options):
                self.assertEqual(options.user_verification, UserVerificationRequirement.REQUIRED)
                self.assertEqual(options.allow_credentials[0].id, credential_id)
                data = CollectedClientData.create("webauthn.get", options.challenge, ORIGIN)
                flags = AuthenticatorData.FLAG.UP
                if verified:
                    flags |= AuthenticatorData.FLAG.UV
                auth = AuthenticatorData.create(hashlib.sha256(RP.encode()).digest(), flags, 1)
                signature = key.sign(bytes(auth) + data.hash, ec.ECDSA(hashes.SHA256()))
                result = Mock()
                result.get_response.return_value = AuthenticationResponse(
                    raw_id=credential_id,
                    response=AuthenticatorAssertionResponse(
                        client_data=data, authenticator_data=auth, signature=signature
                    ),
                )
                return result

            verified = True
            stub = client.return_value.get_assertion
            stub.side_effect = assertion
            self.assertTrue(verify(1, path, "library", "request", [3]))
            used = assertion(stub.call_args.args[0])
            stub.side_effect = None
            stub.return_value = used
            with self.assertRaises(ValueError):
                verify(1, path, "library", "request", [3, 4])
            verified = False
            stub.side_effect = assertion
            with self.assertRaises(ValueError):
                verify(1, path, "library", "request", [3])
